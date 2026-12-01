import asyncio
import json
import os
import io
import time
from fastapi import FastAPI, UploadFile, File, Form, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, Response
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime

from database.models import init_db, SessionLocal, Sprint, Feature, Prioritization
from utils.data_parser import excel_to_canonical_json
from utils.ollama_client import health_check as ollama_health_check, gpu_in_use
from engine.quantitative import process_quantitative
from engine.semantic import (evaluate_semantics, evaluate_semantics_batch, estimate_batch_seconds,
                             prepare_run, invalidate_items)
from engine.fusion import fuse_scores
from engine.retrospective import analyze_sprint_retro
from engine.estimation import suggest_hours
from utils.logger import get_logger

init_db()
logger = get_logger("API_Main")
STRATEGIC_CONTEXT_PATH = os.path.join(os.path.dirname(__file__), "data", "strategic_context.txt")
WEIGHTS_PATH           = os.path.join(os.path.dirname(__file__), "data", "weights.json")
DEFAULT_WEIGHTS        = {"quantitative_weight": 0.4, "semantic_weight": 0.4, "strategic_weight": 0.2}


def _valid_weights(w: dict) -> bool:
    try:
        vals = [float(w[k]) for k in DEFAULT_WEIGHTS]
    except (KeyError, TypeError, ValueError):
        return False
    return all(0.0 <= v <= 1.0 for v in vals) and abs(sum(vals) - 1.0) <= 1e-3


def load_weights() -> dict:
    """Lê os pesos persistidos; qualquer problema (ausente/corrompido/inválido) cai no padrão 40/40/20."""
    try:
        with open(WEIGHTS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        w = {k: round(float(data[k]), 4) for k in DEFAULT_WEIGHTS}
        if _valid_weights(w):
            return w
        logger.warning("weights.json inválido — usando pesos padrão 40/40/20.")
    except FileNotFoundError:
        pass
    except Exception as e:
        logger.warning(f"Falha ao ler weights.json ({e}) — usando pesos padrão 40/40/20.")
    return dict(DEFAULT_WEIGHTS)

app = FastAPI(title="HAPM API — Continuous Learning", version="3.1.0")
# Só o frontend local (Vite) pode chamar a API pelo navegador. Com "*", qualquer site
# aberto na mesma máquina conseguiria ler os dados e chamar endpoints destrutivos
# (ex.: DELETE /db/reset) enquanto o HAPM estivesse rodando.
FRONTEND_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
app.add_middleware(CORSMiddleware, allow_origins=FRONTEND_ORIGINS, allow_methods=["*"], allow_headers=["*"])

# ─── Pydantic Models ──────────────────────────────────────────────────────────

class FeatureFeedback(BaseModel):
    feature_id:    int
    actual_effort: float = 0.0
    actual_hours:  Optional[float] = None
    team_feedback: Optional[str] = "Sem feedback."

class FeatureEstimate(BaseModel):
    feature_id:           int
    estimated_hours_team: Optional[float] = None

class EstimatesRequest(BaseModel):
    estimates: List[FeatureEstimate]   # lista vazia = sessão de estimativa pulada

class ContextUpdate(BaseModel):
    content: str

class RetroRequest(BaseModel):
    feedback: List[FeatureFeedback]
    ended_at: Optional[str] = None   # "YYYY-MM-DD" — permite datas retroativas em demonstrações

class CreateSprintRequest(BaseModel):
    sprint_name:          Optional[str]  = None
    backlog:              list
    weight_configuration: Optional[dict] = None
    prioritization_id:    Optional[int]  = None

class PrioritizationRename(BaseModel):
    name: str

class GlobalInclusionRequest(BaseModel):
    ranks: List[int] = []   # ranks no backlog global; conjunto desejado (idempotente)

class WeightsUpdate(BaseModel):
    quantitative_weight: float
    semantic_weight:     float
    strategic_weight:    float

# ─── DB Dependency ────────────────────────────────────────────────────────────

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ─── Health & Debug ───────────────────────────────────────────────────────────

@app.get("/health", tags=["Sistema"])
async def health():
    return {"status": "online", "version": "3.1.0", "ai_backend": "Ollama (local)"}

@app.get("/health/ollama", tags=["Sistema"])
async def check_ollama():
    return await ollama_health_check()

@app.get("/debug/context", tags=["Debug"])
async def debug_context():
    from engine.context_injector import get_strategic_context
    ctx = get_strategic_context()
    return {"has_previous_learnings": "[APRENDIZADOS" in ctx, "full_context": ctx,
            "preview": ctx[:400] + "..." if len(ctx) > 400 else ctx}

# ─── Contexto Estratégico ─────────────────────────────────────────────────────

@app.get("/strategic-context", tags=["Configuração"])
async def get_strategic_context_api():
    try:
        with open(STRATEGIC_CONTEXT_PATH, "r", encoding="utf-8") as f:
            return {"content": f.read()}
    except FileNotFoundError:
        return {"content": ""}

@app.put("/strategic-context", tags=["Configuração"])
async def update_strategic_context_api(body: ContextUpdate):
    os.makedirs(os.path.dirname(STRATEGIC_CONTEXT_PATH), exist_ok=True)
    with open(STRATEGIC_CONTEXT_PATH, "w", encoding="utf-8") as f:
        f.write(body.content)
    logger.info(f"Contexto estratégico atualizado ({len(body.content)} chars).")
    return {"message": "Contexto atualizado.", "chars": len(body.content)}


@app.get("/weights", tags=["Configuração"])
async def get_weights():
    return load_weights()


@app.put("/weights", tags=["Configuração"])
async def update_weights(body: WeightsUpdate):
    w = {"quantitative_weight": round(body.quantitative_weight, 4),
         "semantic_weight":     round(body.semantic_weight, 4),
         "strategic_weight":    round(body.strategic_weight, 4)}
    if not _valid_weights(w):
        raise HTTPException(400, "Pesos inválidos: cada peso deve estar entre 0 e 1 e a soma dos três deve ser 1.0.")
    os.makedirs(os.path.dirname(WEIGHTS_PATH), exist_ok=True)
    with open(WEIGHTS_PATH, "w", encoding="utf-8") as f:
        json.dump(w, f, indent=2)
    logger.info(f"Pesos da fusão atualizados: {w}")
    return {"message": "Pesos atualizados. Valem a partir da próxima priorização.", **w}

# ─── Template Excel ───────────────────────────────────────────────────────────

@app.get("/template", tags=["Utilitários"])
async def download_template():
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Backlog HAPM"
    COLS = [
        ("title",44),("description",64),("reach",14),("impact",12),
        ("confidence",14),("effort_story_points",20),("business_value",18),
        ("time_criticality",20),("risk_reduction",18),("job_size",14),
        ("strategic_alignment",22),
    ]
    blue  = PatternFill("solid", fgColor="2563EB")
    light = PatternFill("solid", fgColor="F8FAFC")
    for c, (key, width) in enumerate(COLS, 1):
        h = ws.cell(row=1, column=c, value=key)
        h.font = Font(bold=True, color="FFFFFF", size=11)
        h.fill = blue
        h.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(c)].width = width
    ws.row_dimensions[1].height = 24
    ROWS = [
        ["Login com Google (SSO)","Autenticação social via OAuth 2.0 para reduzir fricção no onboarding.",5000,8,80,8,8,7,5,8,8],
        ["Dashboard analytics em tempo real","Painel com gráficos interativos via WebSockets exibindo KPIs em tempo real.",3000,7,70,13,7,5,3,13,6],
        ["Refatoração da camada de segurança","Substituir sessões PHP por JWT. Necessário para conformidade com LGPD.",None,None,90,None,None,9,9,None,None],
        ["Assistente IA para relatórios","LLM para geração de relatórios em linguagem natural.",2000,8,60,21,8,4,3,21,8],
    ]
    for r, row in enumerate(ROWS, 2):
        for c, val in enumerate(row, 1):
            cell = ws.cell(row=r, column=c, value=val)
            if r % 2 == 0: cell.fill = light
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf); buf.seek(0)
    return Response(content=buf.read(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=backlog_hapm_template.xlsx"})

# ─── Reset ────────────────────────────────────────────────────────────────────

@app.delete("/db/reset", tags=["Sistema"])
async def reset_database(confirm: str = Query("")):
    if confirm != "CONFIRMAR":
        raise HTTPException(400, "Envie ?confirm=CONFIRMAR para confirmar o reset.")
    from database.models import Base, engine
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    logger.warning("Banco resetado.")
    return {"message": "Banco resetado."}

# ─── Priorização com SSE ──────────────────────────────────────────────────────

# Cadência do sinal de vida durante a chamada em lote (que não emite nada até terminar)
BATCH_HEARTBEAT_SECONDS = 5.0

async def _prioritization_pipeline(backlog_items: list, persist_result):
    """Pipeline completo (semântico → quantitativo → fusão) como stream SSE.
    `persist_result(result) -> prioritization_id` decide onde salvar (draft novo ou existente)."""
    def emit(d): return f"data: {json.dumps(d, ensure_ascii=False)}\n\n"
    system_data = {"weight_configuration": load_weights(), "backlog": backlog_items}
    total = len(backlog_items)

    on_gpu = await gpu_in_use()          # None = indeterminado → assume CPU e declara a premissa
    eta    = estimate_batch_seconds(total, on_gpu is True)
    yield emit({"type": "start", "total": total, "eta_seconds": eta,
                "eta_basis": "gpu" if on_gpu else ("cpu" if on_gpu is False else "cpu_assumed")})

    # Avaliação semântica COMPARATIVA: o backlog inteiro vai numa chamada só e popula o
    # cache do motor. Item a item o llama3 satura na resposta modal e o componente S vira
    # constante — ver a nota de calibragem em engine/semantic.py. O laço abaixo segue
    # emitindo os mesmos eventos por feature (o cache responde na hora).
    yield emit({"type": "step", "message": f"Análise comparativa em lote: as {total} histórias vão ao Ollama em uma chamada única — os resultados aparecem todos de uma vez."})

    # Sem isto a UI fica minutos sem sinal e parece travada: os eventos por feature só
    # saem DEPOIS da resposta completa. O heartbeat mostra tempo decorrido contra o
    # estimado — honesto, sem inventar progresso por história que não existe.
    # Contexto injetado (estratégico + diretrizes) lido UMA vez: o lote e o item a item
    # usam o mesmo, e ele faz parte da chave do cache semântico.
    semantic_run = prepare_run(system_data["backlog"])
    batch_task = asyncio.create_task(evaluate_semantics_batch(system_data["backlog"], semantic_run))
    started_at = time.monotonic()
    while True:
        done, _ = await asyncio.wait({batch_task}, timeout=BATCH_HEARTBEAT_SECONDS)
        if done:
            break
        yield emit({"type": "batch_progress", "elapsed": int(time.monotonic() - started_at),
                    "eta_seconds": eta, "total": total})
    try:
        primed = batch_task.result()
    except Exception as exc:
        logger.error(f"Lote semântico falhou: {exc}")
        primed = 0
    yield emit({"type": "batch_done", "elapsed": int(time.monotonic() - started_at)})

    if primed:
        yield emit({"type": "info", "message": f"Lote avaliado: {primed}/{total} histórias pontuadas umas contra as outras."})
    if primed < total:
        yield emit({"type": "info", "message": f"{total - primed} história(s) sem resultado no lote — serão analisadas individualmente."})

    for i, item in enumerate(system_data["backlog"]):
        title = item.get("title", f"Feature {i+1}")
        yield emit({"type": "analyzing", "current": i+1, "total": total, "feature": title})
        ai_data = await evaluate_semantics(item, semantic_run)
        item["innovation_score"]      = ai_data.get("innovation_score",      5)
        item["risk_adjustment_score"] = ai_data.get("risk_adjustment_score", 5)
        item["semantic_value_score"]  = ai_data.get("semantic_value_score",  5)
        item["ai_justification"]      = ai_data.get("ai_justification",      "")
        imputed_list = []
        for metric, value in ai_data.get("imputed_metrics", {}).items():
            if item.get(metric) is None:
                item[metric] = value
                imputed_list.append({"key": metric, "value": value})
        yield emit({"type":"feature_done","current":i+1,"total":total,"feature":title,
                    "scores":{"innovation":item["innovation_score"],"risk":item["risk_adjustment_score"],"value":item["semantic_value_score"]},
                    "justification":item["ai_justification"],"imputed":imputed_list})
    yield emit({"type":"step","message":"Calculando RICE, WSJF e Value/Effort (motor quantitativo)…"})
    system_data["backlog"] = process_quantitative(system_data["backlog"])
    w = system_data["weight_configuration"]
    yield emit({"type":"step","message":f"Aplicando fusão híbrida {round(w['quantitative_weight']*100)}/{round(w['semantic_weight']*100)}/{round(w['strategic_weight']*100)} com normalização Min-Max…"})
    result = fuse_scores(system_data)
    prio_id = persist_result(result)
    yield emit({"type":"complete","result":result,"prioritization_id":prio_id})


@app.post("/upload-and-prioritize", tags=["Priorização"])
async def upload_file(file: UploadFile = File(...), name: Optional[str] = Form(None)):
    """`name` é opcional: quando ausente ou vazio, o nome segue sendo derivado do arquivo.
    Serve para o usuário desambiguar priorizações homônimas antes de executar."""
    logger.info(f"Upload: '{file.filename}'")
    backlog_items = excel_to_canonical_json(file.file)
    custom_name = (name or "").strip()

    def persist_as_new_draft(result):
        # Persiste automaticamente como rascunho — a priorização não se perde em reload nem fica presa a uma sprint
        prio_db = SessionLocal()
        try:
            default_name = (custom_name
                            or os.path.splitext(file.filename or "")[0].strip()
                            or "Nova Priorização")
            prio = Prioritization(name=default_name, filename=file.filename,
                                  result_json=json.dumps(result, ensure_ascii=False), status="draft")
            prio_db.add(prio); prio_db.commit(); prio_db.refresh(prio)
            logger.info(f"Priorização '{default_name}' salva como rascunho (#{prio.id}).")
            return prio.id
        finally:
            prio_db.close()

    return StreamingResponse(_prioritization_pipeline(backlog_items, persist_as_new_draft),
                             media_type="text/event-stream",
                             headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

# ─── Dashboard ────────────────────────────────────────────────────────────────

def _mean_abs_pct(pairs) -> Optional[float]:
    """Erro percentual médio absoluto: pares (valor, base) → média de |valor-base|/base*100."""
    errs = [abs(v - b) / b * 100 for v, b in pairs if b]
    return round(sum(errs) / len(errs), 1) if errs else None


@app.get("/dashboard", tags=["Dashboard"])
async def get_dashboard(db: Session = Depends(get_db)):
    """Consolida em uma chamada: velocity por sprint, acurácia equipe × IA (MAPE de horas),
    evolução do delta planejado×real (SP) e projeção de conclusão do backlog em rascunho."""
    closed = db.query(Sprint).filter(Sprint.status == "closed").order_by(Sprint.id).all()

    sprints_out, all_team_pairs, all_ai_pairs = [], [], []
    for s in closed:
        feats = s.features
        planned_sp = round(sum(f.estimated_effort or 0 for f in feats), 1)
        actual_sp  = round(sum(f.actual_effort or 0 for f in feats), 1)

        # MAPE de horas (base = horas reais); só histórias com os valores necessários
        team_pairs = [(f.estimated_hours_team, f.actual_hours) for f in feats
                      if f.actual_hours and f.estimated_hours_team is not None]
        ai_pairs   = [(f.suggested_hours_ai, f.actual_hours) for f in feats
                      if f.actual_hours and f.suggested_hours_ai is not None]
        all_team_pairs += team_pairs
        all_ai_pairs   += ai_pairs

        # Delta planejado×real em SP (base = planejado, convenção da retro)
        delta_pairs = [(f.actual_effort, f.estimated_effort) for f in feats
                       if f.estimated_effort and f.actual_effort is not None]

        sprints_out.append({
            "id": s.id, "name": s.name,
            "ended_at": s.ended_at.isoformat() if s.ended_at else None,
            "planned_sp": planned_sp, "actual_sp": actual_sp,
            "team_mape": _mean_abs_pct(team_pairs), "team_n": len(team_pairs),
            "ai_mape":   _mean_abs_pct(ai_pairs),   "ai_n":   len(ai_pairs),
            "sp_delta_pct": _mean_abs_pct(delta_pairs), "sp_delta_n": len(delta_pairs),
            "ai_learnings": s.ai_learnings,
        })

    avg_velocity = round(sum(x["planned_sp"] for x in sprints_out) / len(sprints_out), 1) if sprints_out else None

    # Backlog restante: soma de SP dos drafts não promovidos
    drafts = db.query(Prioritization).filter(Prioritization.status == "draft").all()
    remaining_sp, remaining_items = 0.0, 0
    for p in drafts:
        try:
            backlog = json.loads(p.result_json).get("backlog", [])
        except (json.JSONDecodeError, TypeError):
            continue
        for item in backlog:
            remaining_items += 1
            try:
                remaining_sp += float(item.get("effort_story_points") or 0)
            except (TypeError, ValueError):
                pass
    remaining_sp = round(remaining_sp, 1)

    projected = round(remaining_sp / avg_velocity, 1) if avg_velocity and remaining_sp > 0 else None

    return {
        "sprints": sprints_out,
        "average_velocity": avg_velocity,
        "accuracy_summary": {"team_mape": _mean_abs_pct(all_team_pairs), "team_n": len(all_team_pairs),
                             "ai_mape":   _mean_abs_pct(all_ai_pairs),   "ai_n":   len(all_ai_pairs)},
        "backlog_remaining": {"draft_count": len(drafts), "items": remaining_items, "total_sp": remaining_sp},
        "projected_sprints": projected,
    }

# ─── Priorizações salvas (drafts) ─────────────────────────────────────────────

LEFTOVER_NAME = "Backlog Global — pendentes"


def _get_global_leftover(db: Session):
    return db.query(Prioritization).filter(Prioritization.origin == "leftover").first()


def _rerank(items: list) -> list:
    """Ranks precisam ser únicos no draft (o frontend usa priority_rank como chave/seleção)."""
    for idx, it in enumerate(items):
        it["priority_rank"] = idx + 1
    return items


def _item_key(it: dict) -> str:
    """Identidade de um item entre CÓPIAS (draft × backlog global) — o rank muda de um lado
    para o outro. Mesma convenção de chave do cache semântico: título + descrição."""
    return f"{(it.get('title') or '').strip().lower()}::{(it.get('description') or '').strip().lower()}"


def _score_of(it: dict) -> float:
    try:
        return float(it.get("final_priority_score") or 0)
    except (TypeError, ValueError):
        return 0.0


def _remove_from_global_leftover(db: Session, keys: set) -> int:
    """Tira do backlog global os itens que foram promovidos a sprint por OUTRA priorização
    (incorporação + seleção). Global vazio → excluído, como na promoção parcial dele mesmo."""
    glob = _get_global_leftover(db)
    if not glob or not keys:
        return 0
    try:
        gfull = json.loads(glob.result_json)
        gitems = gfull.get("backlog", [])
    except (json.JSONDecodeError, TypeError):
        return 0
    remaining = [it for it in gitems if _item_key(it) not in keys]
    removed = len(gitems) - len(remaining)
    if not removed:
        return 0
    if remaining:
        gfull["backlog"] = _rerank(remaining)
        glob.result_json = json.dumps(gfull, ensure_ascii=False)
        logger.info(f"Backlog global: {removed} item(ns) removido(s) — promovidos via outra priorização.")
    else:
        db.delete(glob)
        db.flush()   # o append de sobras logo abaixo precisa enxergar o global já removido
        logger.info("Backlog global esvaziado após promoção dos itens incorporados — excluído.")
    return removed


def _append_to_global_leftover(db: Session, items: list, source_name: str, weight_conf=None):
    """Anexa itens ao backlog global único (criando-o se não existir). Marca a análise como
    não-unificada quando mistura rodadas de Min-Max distintas (scores não comparáveis)."""
    for it in items:
        it.setdefault("source_name", source_name)

    glob = _get_global_leftover(db)
    if glob:
        try:
            gfull = json.loads(glob.result_json)
            gitems = gfull.get("backlog", [])
        except (json.JSONDecodeError, TypeError):
            gfull, gitems = {}, []
        gitems.extend(items)
        gfull["backlog"] = _rerank(gitems)
        gfull["unified_analysis"] = False   # rodadas diferentes → repriorizar para unificar
        glob.result_json = json.dumps(gfull, ensure_ascii=False)
        logger.info(f"Backlog global: +{len(items)} item(ns) de '{source_name}' (total {len(gitems)}).")
    else:
        payload = {"backlog": _rerank(items), "unified_analysis": True}
        if weight_conf:
            payload["weight_configuration"] = weight_conf
        db.add(Prioritization(name=LEFTOVER_NAME, filename=None,
                              result_json=json.dumps(payload, ensure_ascii=False),
                              status="draft", origin="leftover"))
        logger.info(f"Backlog global criado com {len(items)} item(ns) de '{source_name}'.")


def _migrate_leftover_drafts():
    """Migração leve: funde múltiplos drafts leftover antigos ('Backlog restante — X') no
    backlog global único, inferindo source_name do nome antigo. Idempotente."""
    db = SessionLocal()
    try:
        leftovers = (db.query(Prioritization).filter(Prioritization.origin == "leftover")
                       .order_by(Prioritization.id).all())
        if not leftovers or (len(leftovers) == 1 and leftovers[0].name == LEFTOVER_NAME):
            return
        prefix = "Backlog restante — "
        merged, weight_conf = [], None
        for p in leftovers:
            try:
                full = json.loads(p.result_json)
                items = full.get("backlog", [])
            except (json.JSONDecodeError, TypeError):
                items = []
            weight_conf = weight_conf or (full.get("weight_configuration") if isinstance(full, dict) else None)
            source = p.name[len(prefix):] if p.name.startswith(prefix) else p.name
            for it in items:
                it.setdefault("source_name", source)
            merged.extend(items)
        target = leftovers[0]
        target.name = LEFTOVER_NAME
        payload = {"backlog": _rerank(merged), "unified_analysis": len(leftovers) == 1}
        if weight_conf:
            payload["weight_configuration"] = weight_conf
        target.result_json = json.dumps(payload, ensure_ascii=False)
        for p in leftovers[1:]:
            db.delete(p)
        db.commit()
        logger.info(f"Migração: {len(leftovers)} draft(s) leftover fundidos no backlog global ({len(merged)} itens).")
    finally:
        db.close()


_migrate_leftover_drafts()


@app.get("/prioritizations", tags=["Priorização"])
async def list_prioritizations(db: Session = Depends(get_db)):
    prios = db.query(Prioritization).order_by(Prioritization.id.desc()).all()
    prios.sort(key=lambda p: 0 if p.origin == "leftover" else 1)   # backlog global sempre no topo
    out = []
    for p in prios:
        try:
            item_count = len(json.loads(p.result_json).get("backlog", []))
        except (json.JSONDecodeError, TypeError):
            item_count = 0
        out.append({"id": p.id, "name": p.name, "filename": p.filename, "status": p.status,
                    "origin": p.origin, "item_count": item_count, "sprint_id": p.sprint_id,
                    "created_at": p.created_at.isoformat() if p.created_at else None})
    return out


@app.get("/prioritizations/{prio_id}", tags=["Priorização"])
async def get_prioritization(prio_id: int, db: Session = Depends(get_db)):
    p = db.query(Prioritization).filter(Prioritization.id == prio_id).first()
    if not p:
        raise HTTPException(404, "Priorização não encontrada.")
    return {"id": p.id, "name": p.name, "filename": p.filename, "status": p.status,
            "origin": p.origin, "sprint_id": p.sprint_id,
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "result": json.loads(p.result_json)}


@app.patch("/prioritizations/{prio_id}", tags=["Priorização"])
async def rename_prioritization(prio_id: int, data: PrioritizationRename, db: Session = Depends(get_db)):
    p = db.query(Prioritization).filter(Prioritization.id == prio_id).first()
    if not p:
        raise HTTPException(404, "Priorização não encontrada.")
    name = data.name.strip()
    if not name:
        raise HTTPException(400, "O nome da priorização não pode ser vazio.")
    p.name = name
    db.commit()
    return {"message": "Priorização renomeada.", "id": p.id, "name": p.name}


@app.put("/prioritizations/{prio_id}/global-items", tags=["Priorização"])
async def set_global_items(prio_id: int, data: GlobalInclusionRequest, db: Session = Depends(get_db)):
    """Define QUAIS itens do backlog global estão incorporados a esta priorização de upload.

    Operação de CONJUNTO (idempotente): recebe os ranks desejados no global e o draft passa a
    conter exatamente esses — desmarcar remove. A incorporação é uma CÓPIA: o item só sai do
    global quando a sprint é promovida com ele selecionado (`_remove_from_global_leftover`).
    Misturar rodadas de Min-Max distintas zera a comparabilidade → `unified_analysis=False`."""
    p = db.query(Prioritization).filter(Prioritization.id == prio_id).first()
    if not p:
        raise HTTPException(404, "Priorização não encontrada.")
    if p.status == "promoted":
        raise HTTPException(409, "Priorização já promovida a sprint — não aceita novos itens.")
    if p.origin == "leftover":
        raise HTTPException(400, "O backlog global não pode incorporar a si mesmo.")

    try:
        full = json.loads(p.result_json)
        items = full.get("backlog", [])
    except (json.JSONDecodeError, TypeError):
        raise HTTPException(400, "Resultado armazenado inválido.")

    own = [it for it in items if not it.get("from_global")]   # itens do próprio upload
    own_keys = {_item_key(it) for it in own}

    glob = _get_global_leftover(db)
    wanted = set(data.ranks or [])
    incorporated = []
    if glob and wanted:
        try:
            gitems = json.loads(glob.result_json).get("backlog", [])
        except (json.JSONDecodeError, TypeError):
            gitems = []
        for it in gitems:
            if it.get("priority_rank") in wanted and _item_key(it) not in own_keys:
                copy = dict(it)
                copy["from_global"] = True
                copy.setdefault("source_name", glob.name)
                incorporated.append(copy)

    merged = own + incorporated
    merged.sort(key=_score_of, reverse=True)
    full["backlog"] = _rerank(merged)
    # Sem itens do global, o conjunto voltou a ser de uma única rodada → comparável de novo
    full["unified_analysis"] = not incorporated
    p.result_json = json.dumps(full, ensure_ascii=False)
    db.commit()
    logger.info(f"Priorização #{p.id} ('{p.name}'): {len(incorporated)} item(ns) do backlog global "
                f"incorporado(s) — total {len(merged)}.")
    return {"message": "Itens do backlog global atualizados.", "id": p.id,
            "included": len(incorporated), "total": len(merged), "result": full}


@app.post("/prioritizations/{prio_id}/reprioritize", tags=["Priorização"])
async def reprioritize(prio_id: int, db: Session = Depends(get_db)):
    """Reexecuta o pipeline completo (semântico + quantitativo + fusão) sobre os itens armazenados,
    usando o contexto estratégico e as diretrizes de calibragem ATUAIS. Salva no próprio draft (SSE)."""
    p = db.query(Prioritization).filter(Prioritization.id == prio_id).first()
    if not p:
        raise HTTPException(404, "Priorização não encontrada.")
    if p.status == "promoted":
        raise HTTPException(409, "Priorização já promovida a sprint — não pode ser repriorizada.")
    try:
        items = json.loads(p.result_json).get("backlog", [])
    except (json.JSONDecodeError, TypeError):
        raise HTTPException(400, "Resultado armazenado inválido.")
    if not items:
        raise HTTPException(400, "Priorização sem itens para repriorizar.")

    # "Repriorizar com IA" sempre reanalisa: descarta as análises destes itens em cache,
    # mesmo que o contexto injetado não tenha mudado desde a última rodada
    invalidate_items(items)

    def persist_in_place(result):
        result["unified_analysis"] = True   # pipeline rodou sobre o conjunto todo — scores comparáveis
        p.result_json = json.dumps(result, ensure_ascii=False)
        db.commit()
        logger.info(f"Priorização #{p.id} ('{p.name}') repriorizada com contexto atual (análise unificada).")
        return p.id

    logger.info(f"Repriorizando '{p.name}' (#{p.id}) — {len(items)} itens, sem novo xlsx.")
    return StreamingResponse(_prioritization_pipeline(items, persist_in_place),
                             media_type="text/event-stream",
                             headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})


@app.delete("/prioritizations/{prio_id}", tags=["Priorização"])
async def delete_prioritization(prio_id: int, db: Session = Depends(get_db)):
    p = db.query(Prioritization).filter(Prioritization.id == prio_id).first()
    if not p:
        raise HTTPException(404, "Priorização não encontrada.")
    db.delete(p); db.commit()
    logger.info(f"Priorização #{prio_id} excluída.")
    return {"message": "Priorização excluída.", "id": prio_id}

# ─── Sprint ───────────────────────────────────────────────────────────────────

@app.post("/sprints/create", tags=["Sprint"])
async def create_sprint(data: CreateSprintRequest, db: Session = Depends(get_db)):
    """Cria sprint apenas com os itens selecionados pelo time. Bloqueia se já houver uma sprint ativa."""
    if not data.backlog:
        raise HTTPException(400, "Selecione ao menos uma feature para iniciar a sprint.")

    active = db.query(Sprint).filter(Sprint.status == "active").first()
    if active:
        raise HTTPException(409, f"Sprint ativa já existe: '{active.name}' (#{active.id}). Encerre antes de criar uma nova.")

    sprint_count = db.query(Sprint).count()
    name = (data.sprint_name or "").strip() or f"Sprint {sprint_count + 1}"

    new_sprint = Sprint(name=name, status="active", started_at=datetime.utcnow())
    db.add(new_sprint); db.commit(); db.refresh(new_sprint)

    feature_map = []
    for item in data.backlog:
        feat = Feature(
            sprint_id=new_sprint.id, title=item.get("title"),
            description=item.get("description",""),
            estimated_effort=float(item.get("effort_story_points") or 0),
            final_priority_score=item.get("final_priority_score"),
            priority_rank=item.get("priority_rank"),
            priority_category=item.get("priority_category"),
        )
        db.add(feat); db.flush()
        feature_map.append({"title": feat.title, "db_id": feat.id})

    if data.prioritization_id:
        prio = db.query(Prioritization).filter(Prioritization.id == data.prioritization_id).first()
        if prio:
            try:
                full = json.loads(prio.result_json)
                all_items = full.get("backlog", [])
            except (json.JSONDecodeError, TypeError):
                full, all_items = {}, []
            selected_ranks = {item.get("priority_rank") for item in data.backlog}
            leftover_items = [it for it in all_items if it.get("priority_rank") not in selected_ranks]

            if prio.origin == "leftover":
                # Backlog global: selecionados saem, restantes ficam — ele NUNCA vira promoted
                # (segue como o único leftover); vazio após promoção total → excluído
                if leftover_items:
                    full["backlog"] = leftover_items
                    prio.result_json = json.dumps(full, ensure_ascii=False)
                    logger.info(f"Backlog global: {len(selected_ranks)} item(ns) promovidos, {len(leftover_items)} permanecem.")
                else:
                    db.delete(prio)
                    logger.info("Backlog global esvaziado após promoção total — excluído.")
            else:
                prio.status = "promoted"
                prio.sprint_id = new_sprint.id

                # Itens que vieram do backlog global (incorporados nesta priorização):
                #   selecionados  → saem do global (a cópia virou sprint; manter duplicaria)
                #   não marcados  → permanecem lá, e NÃO voltam pelo append (seria duplicata)
                selected_items = [it for it in all_items if it.get("priority_rank") in selected_ranks]
                promoted_from_global = {_item_key(it) for it in selected_items if it.get("from_global")}
                if promoted_from_global:
                    _remove_from_global_leftover(db, promoted_from_global)

                # Sobras do próprio upload vão para o backlog global — nada do ranking se perde
                own_leftover = [it for it in leftover_items if not it.get("from_global")]
                if own_leftover:
                    _append_to_global_leftover(db, own_leftover, source_name=prio.name,
                                               weight_conf=full.get("weight_configuration"))

    db.commit()
    logger.info(f"Sprint '{name}' (#{new_sprint.id}) criada com {len(feature_map)} features.")
    return {"message":"Sprint criada.","sprint_id":new_sprint.id,"sprint_name":name,"feature_map":feature_map}


@app.post("/sprints/{sprint_id}/retrospective", tags=["Sprint"])
async def close_sprint_retro(sprint_id: int, data: RetroRequest, db: Session = Depends(get_db)):
    """Fecha a sprint com SSE streaming — emite logs do processamento em tempo real."""
    sprint = db.query(Sprint).filter(Sprint.id == sprint_id).first()
    if not sprint:
        raise HTTPException(404, "Sprint não encontrada.")

    ended_at = datetime.utcnow()
    if data.ended_at:
        try:
            ended_at = datetime.fromisoformat(data.ended_at)
        except ValueError:
            raise HTTPException(400, f"Data de término inválida: '{data.ended_at}'. Use o formato YYYY-MM-DD.")

    sprint_features = []
    for fb in data.feedback:
        feature = db.query(Feature).filter(Feature.id == fb.feature_id).first()
        if feature:
            feature.actual_effort = fb.actual_effort
            feature.actual_hours  = fb.actual_hours
            feature.team_feedback = fb.team_feedback
            sprint_features.append({"title":feature.title,"estimated":feature.estimated_effort,
                                     "actual":feature.actual_effort,"feedback":feature.team_feedback})
    db.commit()

    async def retro_stream():
        def emit(d): return f"data: {json.dumps(d, ensure_ascii=False)}\n\n"
        n = len(sprint_features)
        # Estimativa fixa: a retro faz UMA chamada consolidada ao Ollama, não uma por feature
        yield emit({"type":"start","message":f"Iniciando análise de retrospectiva com {n} features…","estimated_seconds":45})

        overruns, underruns = [], []
        for f in sprint_features:
            est = float(f.get("estimated") or 0)
            act = float(f.get("actual") or 0)
            if est > 0:
                pct = round(((act - est) / est) * 100, 1)
                (overruns if act > est else underruns).append({"feature": f["title"], "pct": pct})

        yield emit({"type":"step","message":f"Deltas computados: {len(overruns)} overruns, {len(underruns)} underruns de {n} features."})

        if overruns:
            worst = max(overruns, key=lambda x: x["pct"])
            yield emit({"type":"step","message":f"Maior overrun: '{worst['feature']}' (+{worst['pct']}% acima do estimado)."})
        if underruns:
            best = min(underruns, key=lambda x: x["pct"])
            yield emit({"type":"step","message":f"Maior underrun: '{best['feature']}' ({best['pct']}% abaixo do estimado)."})

        yield emit({"type":"analyzing","message":"Ollama analisando padrões e gerando perguntas reflexivas…"})

        retro = await analyze_sprint_retro(sprint_features)

        sprint.status      = "closed"
        sprint.ended_at    = ended_at
        sprint.ai_learnings = retro.get("ai_learnings_for_next_sprint", "")
        db.commit()
        logger.info(f"Sprint #{sprint_id} fechada. Lição: '{sprint.ai_learnings[:80]}'")
        yield emit({"type":"complete","result":retro})

    return StreamingResponse(retro_stream(), media_type="text/event-stream",
                             headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})


@app.post("/sprints/{sprint_id}/suggest-estimates", tags=["Sprint"])
async def suggest_sprint_estimates(sprint_id: int, db: Session = Depends(get_db)):
    """Gera sugestões de horas por história (SSE) com base em features de sprints fechadas
    que tenham actual_hours. Sem histórico, não chama o Ollama. Persiste suggested_hours_ai."""
    sprint = db.query(Sprint).filter(Sprint.id == sprint_id).first()
    if not sprint:
        raise HTTPException(404, "Sprint não encontrada.")

    features = (db.query(Feature).filter(Feature.sprint_id == sprint_id)
                  .order_by(Feature.priority_rank).all())
    history_rows = (db.query(Feature).join(Sprint, Feature.sprint_id == Sprint.id)
                      .filter(Sprint.status == "closed", Feature.actual_hours.isnot(None)).all())
    history = [{"title": h.title, "description": h.description, "actual_hours": h.actual_hours}
               for h in history_rows]

    async def suggest_stream():
        def emit(d): return f"data: {json.dumps(d, ensure_ascii=False)}\n\n"
        n = len(features)

        if not history:
            yield emit({"type":"start","total":n,"history_count":0,"estimated_seconds":0})
            for i, f in enumerate(features):
                yield emit({"type":"suggestion","current":i+1,"total":n,"feature_id":f.id,"title":f.title,
                            "suggested_hours":None,"similar_items":[],"no_history":True,
                            "justification":"Sem histórico suficiente: nenhuma sprint fechada possui horas reais registradas."})
            yield emit({"type":"complete","suggested":0,
                        "message":"Sem histórico suficiente — nenhuma sugestão gerada. Feche sprints registrando horas reais na retrospectiva."})
            return

        # ~35s por história: uma chamada ao Ollama por item, proporcional ao tamanho da sprint
        yield emit({"type":"start","total":n,"history_count":len(history),"estimated_seconds":n*35})
        suggested = 0
        for i, f in enumerate(features):
            yield emit({"type":"analyzing","current":i+1,"total":n,"feature":f.title})
            s = await suggest_hours({"title": f.title, "description": f.description or ""}, history)
            if s.get("suggested_hours") is not None:
                f.suggested_hours_ai = float(s["suggested_hours"])
                db.commit()   # persiste por história — progresso sobrevive a interrupções
                suggested += 1
            yield emit({"type":"suggestion","current":i+1,"total":n,"feature_id":f.id,"title":f.title,
                        "suggested_hours":s.get("suggested_hours"),
                        "similar_items":s.get("similar_items", []),
                        "justification":s.get("justification", "")})
        logger.info(f"Sprint #{sprint_id}: sugestões da IA geradas para {suggested}/{n} histórias.")
        yield emit({"type":"complete","suggested":suggested,
                    "message":f"Sugestões geradas para {suggested} de {n} histórias."})

    return StreamingResponse(suggest_stream(), media_type="text/event-stream",
                             headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})


@app.put("/sprints/{sprint_id}/estimates", tags=["Sprint"])
async def save_sprint_estimates(sprint_id: int, data: EstimatesRequest, db: Session = Depends(get_db)):
    """Persiste as estimativas de horas do Planning Poker e marca a sessão como concluída.
    Lista vazia = estimativa pulada (a sprint avança para execução mesmo assim)."""
    sprint = db.query(Sprint).filter(Sprint.id == sprint_id).first()
    if not sprint:
        raise HTTPException(404, "Sprint não encontrada.")
    if sprint.status != "active":
        raise HTTPException(409, f"Estimativas só podem ser registradas em sprint ativa (status atual: '{sprint.status}').")

    updated = 0
    for est in data.estimates:
        feature = db.query(Feature).filter(Feature.id == est.feature_id, Feature.sprint_id == sprint_id).first()
        if feature and est.estimated_hours_team is not None:
            feature.estimated_hours_team = float(est.estimated_hours_team)
            updated += 1

    sprint.estimated_at = datetime.utcnow()
    db.commit()
    skipped = len(data.estimates) == 0
    logger.info(f"Sprint #{sprint_id}: estimativas {'puladas' if skipped else f'salvas ({updated} features)'}.")
    return {"message": "Sessão de estimativa pulada." if skipped else f"Estimativas salvas para {updated} feature(s).",
            "updated": updated, "skipped": skipped}


@app.post("/sprints/{sprint_id}/cancel", tags=["Sprint"])
async def cancel_sprint(sprint_id: int, db: Session = Depends(get_db)):
    """Cancela a sprint ativa: sem retrospectiva, sem aprendizado e fora do cálculo de velocity."""
    sprint = db.query(Sprint).filter(Sprint.id == sprint_id).first()
    if not sprint:
        raise HTTPException(404, "Sprint não encontrada.")
    if sprint.status != "active":
        raise HTTPException(409, f"Apenas sprints ativas podem ser canceladas (status atual: '{sprint.status}').")

    sprint.status   = "cancelled"
    sprint.ended_at = datetime.utcnow()
    db.commit()
    logger.info(f"Sprint '{sprint.name}' (#{sprint.id}) cancelada.")
    return {"message": "Sprint cancelada.", "sprint_id": sprint.id}


@app.get("/sprints/velocity", tags=["Sprint"])
async def get_velocity(db: Session = Depends(get_db)):
    """Velocity média (soma de SP planejados por sprint) considerando apenas sprints fechadas."""
    closed = db.query(Sprint).filter(Sprint.status == "closed").order_by(Sprint.id).all()
    per_sprint = [{"sprint_id": s.id, "name": s.name,
                   "total_story_points": round(sum(f.estimated_effort or 0 for f in s.features), 1)}
                  for s in closed]
    avg = round(sum(p["total_story_points"] for p in per_sprint) / len(per_sprint), 1) if per_sprint else None
    return {"closed_sprints": len(per_sprint), "average_velocity": avg, "per_sprint": per_sprint}


@app.get("/sprints", tags=["Sprint"])
async def list_sprints(db: Session = Depends(get_db)):
    sprints = db.query(Sprint).order_by(Sprint.id.desc()).all()
    return [{"id":s.id,"name":s.name,"status":s.status,"ai_learnings":s.ai_learnings,
             "feature_count":len(s.features),
             "created_at":s.created_at.isoformat() if s.created_at else None,
             "started_at":s.started_at.isoformat() if s.started_at else None,
             "ended_at":  s.ended_at.isoformat()   if s.ended_at   else None}
            for s in sprints]


@app.get("/sprints/{sprint_id}/features", tags=["Sprint"])
async def get_sprint_features(sprint_id: int, db: Session = Depends(get_db)):
    sprint = db.query(Sprint).filter(Sprint.id == sprint_id).first()
    if not sprint:
        raise HTTPException(404, "Sprint não encontrada.")
    features = db.query(Feature).filter(Feature.sprint_id == sprint_id).all()
    return {
        "sprint": {"id":sprint.id,"name":sprint.name,"status":sprint.status,
                   "ai_learnings":sprint.ai_learnings,
                   "started_at":sprint.started_at.isoformat() if sprint.started_at else None,
                   "estimated_at":sprint.estimated_at.isoformat() if sprint.estimated_at else None,
                   "ended_at":  sprint.ended_at.isoformat()   if sprint.ended_at   else None},
        "features": [{"id":f.id,"title":f.title,"priority_rank":f.priority_rank,
                      "priority_category":f.priority_category,"final_priority_score":f.final_priority_score,
                      "estimated_effort":f.estimated_effort,"actual_effort":f.actual_effort,
                      "estimated_hours_team":f.estimated_hours_team,"actual_hours":f.actual_hours,
                      "suggested_hours_ai":f.suggested_hours_ai,
                      "team_feedback":f.team_feedback,
                      "delta_pct": round(((f.actual_effort-f.estimated_effort)/f.estimated_effort)*100,1)
                                   if f.actual_effort and f.estimated_effort else None}
                     for f in features]
    }