import json
import os
import io
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, Response
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime

from database.models import init_db, SessionLocal, Sprint, Feature
from utils.data_parser import excel_to_canonical_json
from utils.ollama_client import health_check as ollama_health_check
from engine.quantitative import process_quantitative
from engine.semantic import evaluate_semantics
from engine.fusion import fuse_scores
from engine.retrospective import analyze_sprint_retro
from utils.logger import get_logger

init_db()
logger = get_logger("API_Main")
STRATEGIC_CONTEXT_PATH = os.path.join(os.path.dirname(__file__), "data", "strategic_context.txt")

app = FastAPI(title="HAPM API — Continuous Learning", version="3.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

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

@app.post("/upload-and-prioritize", tags=["Priorização"])
async def upload_file(file: UploadFile = File(...)):
    logger.info(f"Upload: '{file.filename}'")
    backlog_items = excel_to_canonical_json(file.file)

    async def event_stream():
        system_data = {"weight_configuration": {"quantitative_weight":0.4,"semantic_weight":0.4,"strategic_weight":0.2}, "backlog": backlog_items}
        total = len(backlog_items)
        def emit(d): return f"data: {json.dumps(d, ensure_ascii=False)}\n\n"
        yield emit({"type": "start", "total": total})
        for i, item in enumerate(system_data["backlog"]):
            title = item.get("title", f"Feature {i+1}")
            yield emit({"type": "analyzing", "current": i+1, "total": total, "feature": title})
            ai_data = await evaluate_semantics(item)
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
        yield emit({"type":"step","message":"Aplicando fusão híbrida 40/40/20 com normalização Min-Max…"})
        result = fuse_scores(system_data)
        yield emit({"type":"complete","result":result})

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                             headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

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
        yield emit({"type":"start","message":f"Iniciando análise de retrospectiva com {n} features…"})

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
                      "team_feedback":f.team_feedback,
                      "delta_pct": round(((f.actual_effort-f.estimated_effort)/f.estimated_effort)*100,1)
                                   if f.actual_effort and f.estimated_effort else None}
                     for f in features]
    }