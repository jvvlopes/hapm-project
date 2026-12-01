"""
engine/semantic.py
──────────────────────────────────────────────────────────────────────────────
Motor Semântico do HAPM — análise qualitativa via Ollama (Llama3 local).

Responsabilidades:
  1. Avaliar Innovation Score, Risk Score e Semantic Value Score de cada feature.
  2. Data Imputation: inferir métricas quantitativas deixadas em branco pelo PO.
  3. Injetar contexto estratégico e aprendizados de sprints anteriores no prompt.

CALIBRAGEM (lição da validação com os cenários do PAR)
──────────────────────────────────────────────────────
A avaliação era feita item a item com temperature=0.1 e sem âncoras de escala.
O resultado saturava: o llama3 devolvia a MESMA tripla para quase todo o backlog,
o componente S virava constante e a fusão híbrida colapsava para o motor
quantitativo. Três correções, nesta ordem de importância:

  1. Avaliação EM LOTE (`evaluate_semantics_batch`): o modelo recebe o backlog
     inteiro e pontua as histórias umas CONTRA as outras. Sem as concorrentes à
     vista não existe base de comparação e ele cai no valor mais provável.
  2. Âncoras de escala (`_SCORING_RUBRIC`): faixas descritivas do que caracteriza
     nota baixa, média e alta em cada dimensão.
  3. Temperatura acima de 0.3: em 0.1 o modelo repete a resposta modal.

O modo item a item continua existindo como FALLBACK — usado quando o lote falha
no parsing ou volta incompleto.
──────────────────────────────────────────────────────────────────────────────
"""
import hashlib
from dataclasses import dataclass

from .context_injector import get_strategic_context
from utils.logger import get_logger
from utils.ollama_client import generate_json, safe_parse_json

logger = get_logger("SemanticEngine")

# Cache em memória para evitar rechamadas na mesma sessão.
# A chave inclui a impressão digital de TUDO o que entra no prompt além da própria
# história (`SemanticRun.fingerprint`): contexto estratégico + diretrizes de calibragem
# e a composição do backlog avaliado junto (a nota é comparativa). Chave só por
# título+descrição fazia uma nova priorização, depois da retrospectiva, reaproveitar
# as notas antigas — a diretriz recém-gerada nunca chegava ao modelo.
# A repriorização ainda chama `invalidate_items()` para forçar uma reanálise nova.
_RESPONSE_CACHE: dict[str, dict] = {}


@dataclass(frozen=True)
class SemanticRun:
    """O que entra no prompt além de cada história, lido UMA vez por lote."""
    context: str
    fingerprint: str


def prepare_run(items: list[dict]) -> SemanticRun:
    """Lê o contexto injetado (estratégico + diretrizes) uma vez e calcula a impressão
    digital do lote. Usar o mesmo `SemanticRun` no lote e no item a item garante que
    uma sprint fechada no meio do processamento não misture dois contextos."""
    context = get_strategic_context()
    digest = hashlib.sha256(context.encode("utf-8"))
    for identity in sorted(_item_identity(it) for it in items):
        digest.update(b"\x00" + identity.encode("utf-8"))
    return SemanticRun(context=context, fingerprint=digest.hexdigest()[:16])


def invalidate_items(items: list[dict]) -> int:
    """Remove do cache as análises destas histórias em qualquer contexto (repriorização)."""
    prefixes = {_item_prefix(it) for it in items}
    stale = [k for k in _RESPONSE_CACHE if k.split("|", 1)[-1].startswith(tuple(prefixes))]
    for k in stale:
        del _RESPONSE_CACHE[k]
    return len(stale)

# ─── Parâmetros de calibragem ────────────────────────────────────────────────
# Acima de 0.3 o modelo deixa de colapsar na resposta modal; acima de ~0.6 começa
# a inventar. 0.4 foi o ponto em que a dispersão apareceu sem perder consistência.
SEMANTIC_TEMPERATURE = 0.4

SEMANTIC_MAX_TOKENS = 640      # modo item a item (fallback)
BATCH_TEMPERATURE   = 0.4
BATCH_MAX_ITEMS     = 10       # acima disso o lote é fatiado (janela do llama3 é 8k)
BATCH_TOKENS_ITEM   = 210      # orçamento de saída por história no lote
BATCH_TOKENS_BASE   = 512
BATCH_TIMEOUT       = 1800.0   # uma chamada grande no lugar de N pequenas (CPU é lento)

# Segunda passada, só Data Imputation, quando o lote volta sem `imputed_metrics`
IMPUTE_TOKENS_ITEM = 170
IMPUTE_TOKENS_BASE = 256

# ─── Modelo de custo do lote ─────────────────────────────────────────────────
# A arquitetura antiga era uma chamada por história (~35s cada), e a estimativa
# antiga multiplicava isso. Com a avaliação comparativa existe UMA chamada por
# fatia: o componente fixo domina e o marginal por história é pequeno.
# Calibragem medida nesta máquina em CPU (llama3 8B Q4, 6 threads):
#   8 histórias → ~420s   |   10 histórias → ~450s
# Duas medidas ⇒ fixo ≈ 300s e marginal ≈ 15s/história.
BATCH_COST_FIXED_CPU = 300.0
BATCH_COST_ITEM_CPU  = 15.0
# Com offload em VRAM o custo cai cerca de uma ordem de grandeza.
GPU_SPEEDUP_FACTOR   = 10.0


def estimate_batch_seconds(n_items: int, on_gpu: bool = False) -> int:
    """Tempo estimado da avaliação semântica, respeitando o fatiamento —
    cada fatia de `BATCH_MAX_ITEMS` é uma chamada com seu próprio custo fixo."""
    if n_items <= 0:
        return 0
    total = 0.0
    for start in range(0, n_items, BATCH_MAX_ITEMS):
        chunk = min(BATCH_MAX_ITEMS, n_items - start)
        total += BATCH_COST_FIXED_CPU + BATCH_COST_ITEM_CPU * chunk
    if on_gpu:
        total /= GPU_SPEEDUP_FACTOR
    return int(round(total))

# O llama3 SUPORTA 8192 de contexto, mas o Modelfile não define `num_ctx` e o Ollama
# cai no default dele (2048/4096). Prompt do lote + geração longa estouram essa janela
# e o JSON volta truncado — daí a necessidade de mandar `num_ctx` explícito. Só pedimos
# o que a chamada precisa: janela maior custa KV cache, e em GPU pequena isso derruba
# o runner por falta de memória.
MODEL_CONTEXT_LIMIT = 8192
CTX_FLOOR           = 4096
CTX_MARGIN          = 320
CHARS_PER_TOKEN     = 3        # estimativa conservadora para texto pt/en misturado


def _ctx_for(prompt: str, budget: int) -> int:
    """Janela de contexto suficiente para o prompt + a geração pedida."""
    needed = len(prompt) // CHARS_PER_TOKEN + budget + CTX_MARGIN
    return min(MODEL_CONTEXT_LIMIT, max(CTX_FLOOR, needed))


# ─── Rubrica de pontuação (compartilhada pelos dois modos) ───────────────────
# Âncoras descritivas para três pontos de cada dimensão. As faixas DEFINEM a
# escala — não são exemplos de resposta (regra crítica nº 8): nenhum número
# concreto aparece como valor sugerido, e a instrução proíbe copiar os limites.
_SCORING_RUBRIC = """═══ SCORING RUBRIC — integers 0 to 10 ═══
The bands below DEFINE the scale. They are not a template answer: never copy a
band's wording or reuse its bounds as your score. Derive every number from the
actual story text, and use intermediate values whenever the story sits between
two bands.

innovation_score — how new is this capability for the product?
  band 0-2  : repeats what the product or the market already does — maintenance,
              copy or layout tweak, catching up with a competitor.
  band 4-6  : real improvement over what exists, built with well-known patterns.
  band 8-10 : capability the product does not have and rivals do not offer;
              changes the way the user works.

risk_adjustment_score — technical risk. HIGHER number means MORE risk.
  band 0-2  : isolated change, familiar stack, no integration, easy to revert.
  band 4-6  : touches several modules or an internal integration; needs data
              migration, backfill or non-trivial testing.
  band 8-10 : external dependency, sensitive or financial data, concurrency and
              distributed state, regulatory exposure or hard-to-reverse impact.

semantic_value_score — business and user value inferred from the text.
  band 0-2  : helps few users or is an internal convenience; no measurable outcome.
  band 4-6  : clear gain for a relevant segment, or removes recurring friction.
  band 8-10 : unblocks revenue, retention, compliance or a stated strategic
              objective; affects a large share of the user base."""


_IMPUTATION_RULES = """Estimate realistic values using these constraints:
  reach               → integer 100-10000 (users impacted)
  impact              → integer 1-10
  confidence          → integer 0-100 (percentage)
  effort_story_points → Fibonacci ONLY: 1, 2, 3, 5, 8, 13, 21
  job_size            → Fibonacci ONLY: 1, 2, 3, 5, 8, 13, 21
  business_value      → integer 1-10
  time_criticality    → integer 1-10
  risk_reduction      → integer 1-10
  strategic_alignment → integer 1-10, measured ONLY against the strategic context
                        above: low when the story serves no stated objective,
                        mid when it supports one indirectly, high when it directly
                        advances an objective written in that context.
Imputed values must discriminate between stories just like the scores do — a
backlog where every story gets the same effort or the same alignment has not
been analysed."""


# ─── Interface pública ─────────────────────────────────────────────────────────

async def evaluate_semantics_batch(items: list[dict], run: SemanticRun | None = None) -> int:
    """Avalia o backlog inteiro comparativamente, populando `_RESPONSE_CACHE`.

    Pontuar as histórias umas contra as outras é o que quebra a saturação: sem as
    concorrentes à vista o modelo devolve sempre a mesma tripla. Não levanta
    exceção — o que não for resolvido aqui cai no modo item a item de
    `evaluate_semantics()`, que continua sendo a única porta de saída do motor.

    Args:
        run: contexto injetado já lido para este lote (`prepare_run`). O pipeline passa
             o mesmo `run` para `evaluate_semantics()`; sem ele, é lido aqui.

    Returns:
        Quantas histórias de `items` já estão resolvidas (cache prévio + lote). O que
        faltar será coberto pelo modo item a item.
    """
    run = run or prepare_run(items)
    cached = [it for it in items if _cache_key(it, run) in _RESPONSE_CACHE]
    pending = [it for it in items if _cache_key(it, run) not in _RESPONSE_CACHE]
    if not pending:
        logger.info("[Lote] Todas as histórias já estavam em cache (mesmo contexto injetado).")
        return len(cached)

    resolved = 0

    # Fatia lotes grandes: acima de ~12 histórias o prompt + a resposta estouram o
    # contexto do llama3 e o JSON volta truncado. A comparação relativa continua
    # valendo dentro de cada fatia.
    for start in range(0, len(pending), BATCH_MAX_ITEMS):
        chunk = pending[start:start + BATCH_MAX_ITEMS]
        resolved += await _evaluate_chunk(chunk, run)

    logger.info(f"[Lote] {resolved}/{len(pending)} história(s) avaliadas comparativamente.")
    return len(cached) + resolved


async def evaluate_semantics(item: dict, run: SemanticRun | None = None) -> dict:
    """
    Avalia semanticamente uma feature do backlog usando o Ollama local.

    Serve o cache populado pelo lote quando ele existe; caso contrário faz a
    chamada individual (fallback). O contrato de saída é o mesmo nos dois modos.

    Args:
        item: Feature com campos 'title', 'description' e métricas (podem ser None).
        run:  o mesmo `SemanticRun` do lote, para achar o que ele deixou em cache e
              usar o mesmo contexto. Sem ele, o contexto é lido para esta história.

    Returns:
        dict com:
          - innovation_score (0–10)
          - risk_adjustment_score (0–10)
          - semantic_value_score (0–10)
          - ai_justification (str)
          - imputed_metrics (dict com os valores inferidos pela IA)
    """
    feature_title = (item.get("title") or "").strip()
    feature_desc  = (item.get("description") or "").strip()
    run           = run or prepare_run([item])
    cache_key     = _cache_key(item, run)

    if cache_key in _RESPONSE_CACHE:
        logger.info(f"[Cache HIT] Reutilizando análise para: '{feature_title}'")
        return _RESPONSE_CACHE[cache_key]

    strategic_context  = run.context
    metrics_to_infer   = _find_missing_metrics(item)

    prompt = _build_prompt(feature_title, feature_desc, strategic_context, metrics_to_infer)

    try:
        logger.info(f"[Ollama] Analisando semanticamente (item a item): '{feature_title}'")
        raw      = await generate_json(prompt, temperature=SEMANTIC_TEMPERATURE,
                                       timeout=300.0, max_tokens=SEMANTIC_MAX_TOKENS,
                                       num_ctx=_ctx_for(prompt, SEMANTIC_MAX_TOKENS))
        parsed   = safe_parse_json(raw)

        if not parsed:
            logger.warning(f"Ollama retornou JSON vazio para '{feature_title}'. Usando fallback.")
            return _fallback_result(metrics_to_infer, feature_title)

        result = _validate_result(parsed, metrics_to_infer)

        logger.info(
            f"[Semântica OK] '{feature_title}' | "
            f"Innovation={result['innovation_score']} | "
            f"Risk={result['risk_adjustment_score']} | "
            f"Value={result['semantic_value_score']}"
        )

        _RESPONSE_CACHE[cache_key] = result
        return result

    except ConnectionError as e:
        logger.error(f"Ollama indisponível para '{feature_title}': {e}")
        return _fallback_result(metrics_to_infer, feature_title, error=str(e))
    except Exception as e:
        logger.error(f"Erro inesperado em '{feature_title}': {e}")
        return _fallback_result(metrics_to_infer, feature_title, error=str(e))


# ─── Avaliação em lote ─────────────────────────────────────────────────────────

async def _evaluate_chunk(chunk: list[dict], run: SemanticRun) -> int:
    """Uma chamada ao Ollama para um grupo de histórias. Devolve quantas resolveu."""
    context = run.context
    entries = []
    for idx, it in enumerate(chunk, start=1):
        entries.append({
            "id":      idx,
            "item":    it,
            "title":   (it.get("title") or "").strip() or f"Story {idx}",
            "desc":    (it.get("description") or "").strip(),
            "missing": _find_missing_metrics(it),
        })

    prompt = _build_batch_prompt(entries, context)
    budget = BATCH_TOKENS_BASE + BATCH_TOKENS_ITEM * len(entries)

    try:
        logger.info(f"[Ollama] Avaliação comparativa em lote — {len(entries)} história(s).")
        raw    = await generate_json(prompt, temperature=BATCH_TEMPERATURE,
                                     timeout=BATCH_TIMEOUT, max_tokens=budget,
                                     num_ctx=_ctx_for(prompt, budget))
        parsed = safe_parse_json(raw)
    except ConnectionError as e:
        logger.error(f"[Lote] Ollama indisponível: {e}")
        return 0
    except Exception as e:
        logger.error(f"[Lote] Falha inesperada: {e}")
        return 0

    by_id = _extract_batch_entries(parsed)
    if not by_id:
        logger.warning("[Lote] Resposta sem avaliações reconhecíveis — caindo para item a item.")
        return 0

    # O llama3 gasta o orçamento nos scores e às vezes omite `imputed_metrics` por
    # completo. Sem isso `strategic_alignment` fica None, o padrão conservador entra
    # para todo mundo e o motor E vira constante — a mesma saturação, de lugar trocado.
    # Uma segunda chamada CURTA, só de imputação, preserva os scores comparativos.
    incomplete = [e for e in entries
                  if isinstance(by_id.get(e["id"]), dict) and _imputation_gaps(by_id[e["id"]], e["missing"])]
    if incomplete:
        logger.info(f"[Lote] {len(incomplete)} história(s) sem imputação completa — segunda passada.")
        await _impute_batch(incomplete, context, by_id)

    resolved = 0
    for e in entries:
        payload = by_id.get(e["id"])
        if not isinstance(payload, dict):
            logger.warning(f"[Lote] História #{e['id']} ('{e['title']}') ausente na resposta — irá item a item.")
            continue
        result = _validate_result(payload, e["missing"])
        _RESPONSE_CACHE[_cache_key(e["item"], run)] = result
        resolved += 1
        logger.info(
            f"[Lote OK] '{e['title']}' | Innovation={result['innovation_score']} | "
            f"Risk={result['risk_adjustment_score']} | Value={result['semantic_value_score']}"
        )
    return resolved


def _imputation_gaps(payload: dict, missing: list[str]) -> list[str]:
    """Quais campos de `missing` o modelo deixou de imputar nesta resposta."""
    imputed = payload.get("imputed_metrics")
    if not isinstance(imputed, dict):
        imputed = {}
    return [m for m in missing if imputed.get(m) is None]


async def _impute_batch(entries: list[dict], context: str, by_id: dict) -> None:
    """Segunda passada, só Data Imputation, para as histórias que voltaram incompletas.
    Prompt curto (sem rubrica nem regra comparativa) — o modelo cumpre com muito mais
    consistência quando tem uma tarefa só. Mescla direto em `by_id`; o que ainda faltar
    é completado com o padrão conservador em `_clamp_imputed`."""
    gaps = {e["id"]: _imputation_gaps(by_id[e["id"]], e["missing"]) for e in entries}
    stories = "\n".join(
        f"item_id: {e['id']}\n"
        f"  title: {e['title']}\n"
        f"  description: {(e['desc'] or '(no description provided)')[:280]}\n"
        f"  required_metrics: {gaps[e['id']]}"
        for e in entries
    )
    prompt = f"""You are an expert Product Manager estimating missing backlog metrics.
Respond ONLY with a valid JSON object. No explanations, no markdown.

═══ STORIES ═══
{stories}

═══ STRATEGIC BUSINESS CONTEXT ═══
{context if context else "(no strategic context configured)"}

{_IMPUTATION_RULES}

═══ REQUIRED JSON OUTPUT ═══
For every story, return every key listed in its required_metrics — no key omitted,
no story omitted, item_id copied exactly.
{{
    "imputations": [
        {{
            "item_id": <the item_id of the story>,
            "imputed_metrics": {{ "<every key in this story's required_metrics>": <value> }}
        }}
    ]
}}"""

    budget = IMPUTE_TOKENS_BASE + IMPUTE_TOKENS_ITEM * len(entries)
    try:
        raw = await generate_json(prompt, temperature=BATCH_TEMPERATURE,
                                  timeout=BATCH_TIMEOUT, max_tokens=budget,
                                  num_ctx=_ctx_for(prompt, budget))
        parsed = safe_parse_json(raw)
    except Exception as e:
        logger.warning(f"[Imputação] Segunda passada falhou ({e}) — padrões conservadores entram no lugar.")
        return

    rows = _extract_batch_entries(parsed)
    if not rows:
        logger.warning("[Imputação] Segunda passada sem dados reconhecíveis.")
        return

    filled = 0
    for e in entries:
        row = rows.get(e["id"])
        if not isinstance(row, dict):
            continue
        values = row.get("imputed_metrics")
        if not isinstance(values, dict):
            values = {k: v for k, v in row.items() if k not in ("item_id", "id")}
        target = by_id[e["id"]].setdefault("imputed_metrics", {})
        if not isinstance(target, dict):
            target = {}
            by_id[e["id"]]["imputed_metrics"] = target
        for metric in gaps[e["id"]]:
            if values.get(metric) is not None:
                target[metric] = values[metric]
                filled += 1
    logger.info(f"[Imputação] Segunda passada preencheu {filled} campo(s).")


def _build_batch_prompt(entries: list[dict], context: str) -> str:
    stories = "\n".join(
        f"item_id: {e['id']}\n"
        f"  title: {e['title']}\n"
        f"  description: {e['desc'] if e['desc'] else '(no description provided)'}\n"
        f"  missing_metrics: {e['missing']}"
        for e in entries
    )
    return f"""You are an expert Product Manager and AI analyst for an Agile team.
Score the WHOLE backlog below and respond ONLY with a valid JSON object.
No explanations, no markdown, no extra text — just the JSON.

═══ BACKLOG TO ANALYZE ({len(entries)} stories) ═══
{stories}

═══ STRATEGIC BUSINESS CONTEXT ═══
{context if context else "(no strategic context configured)"}

{_SCORING_RUBRIC}

═══ COMPARATIVE RULE — READ BEFORE SCORING ═══
You are scoring these stories AGAINST EACH OTHER, not one at a time.
1. For each dimension, first put the stories in order, from the one that most
   embodies that dimension to the one that least does.
2. Only then turn each ordering into numbers, keeping the distances visible.
3. Stories of different natures MUST NOT end up with the same trio of scores.
4. On at least two of the three dimensions, the gap between your highest and your
   lowest story must be wide. A backlog where everything lands on the same number
   has not been analysed — go back and separate the stories.
5. Do not reuse one story's scores for another just because both look important.

═══ DATA IMPUTATION — MANDATORY, NOT OPTIONAL ═══
Every story lists its own missing_metrics above. For EACH story you MUST return an
"imputed_metrics" object containing EXACTLY those keys, every one of them filled.
An empty "imputed_metrics", or one missing any key from that story's
missing_metrics, is an INVALID answer — the story would be dropped.
{_IMPUTATION_RULES}

═══ REQUIRED JSON OUTPUT ═══
Checklist before you answer:
  (a) one object per story, same order, no story omitted;
  (b) item_id copied exactly from the story above;
  (c) the three scores present and differentiating the stories;
  (d) imputed_metrics carrying every key from that story's missing_metrics.
{{
    "evaluations": [
        {{
            "item_id": <the item_id of the story>,
            "innovation_score": <integer 0-10>,
            "risk_adjustment_score": <integer 0-10>,
            "semantic_value_score": <integer 0-10>,
            "ai_justification": "<1-2 sentences in Brazilian Portuguese explaining what sets this story apart from the others>",
            "imputed_metrics": {{ "<every key listed in this story's missing_metrics>": <value> }}
        }}
    ]
}}"""


def _extract_batch_entries(parsed) -> dict[int, dict]:
    """Normaliza a resposta do lote em {item_id: payload}.

    O llama3 alterna entre uma lista sob várias chaves, uma lista crua e um dicionário
    indexado pelo id — todas as formas são aceitas para não desperdiçar uma chamada boa.
    """
    if not parsed:
        return {}

    rows = None
    if isinstance(parsed, list):
        rows = parsed
    elif isinstance(parsed, dict):
        for key in ("evaluations", "imputations", "results", "stories", "items", "backlog", "data"):
            if isinstance(parsed.get(key), list):
                rows = parsed[key]
                break
        if rows is None:
            # dicionário indexado pelo id: {"1": {...}, "2": {...}}
            numeric = {}
            for k, v in parsed.items():
                idx = _as_item_id(k)
                if idx is not None and isinstance(v, dict):
                    numeric[idx] = v
            if numeric:
                return numeric

    if not isinstance(rows, list):
        return {}

    out: dict[int, dict] = {}
    for pos, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            continue
        idx = _as_item_id(row.get("item_id", row.get("id")))
        if idx is None:
            idx = pos   # modelo omitiu o id mas respeitou a ordem pedida
        out[idx] = row
    return out


def _as_item_id(value) -> int | None:
    """Aceita 1, '1', 'S1', '#1', 'story 1' — o modelo não é consistente no formato."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        digits = "".join(ch for ch in value if ch.isdigit())
        if digits:
            try:
                return int(digits)
            except ValueError:
                return None
    return None


# ─── Helpers privados ──────────────────────────────────────────────────────────

def _item_prefix(item: dict) -> str:
    return f"{(item.get('title') or '').strip()}::{(item.get('description') or '').strip()}::"


def _item_identity(item: dict) -> str:
    """O que entra no prompt sobre a própria história: título, descrição e as métricas
    a imputar (outra planilha com a mesma história e outros campos em branco pede
    outra imputação)."""
    return _item_prefix(item) + ",".join(sorted(_find_missing_metrics(item)))


def _cache_key(item: dict, run: SemanticRun) -> str:
    return f"{run.fingerprint}|{_item_identity(item)}"


def _find_missing_metrics(item: dict) -> list[str]:
    """Retorna lista de campos numéricos que o PO deixou em branco (None)."""
    SKIP = {"id", "title", "description"}
    return [k for k, v in item.items() if v is None and k not in SKIP]


def _build_prompt(title: str, desc: str, context: str, missing: list[str]) -> str:
    return f"""You are an expert Product Manager and AI analyst for an Agile team.
Analyze the product feature below and respond ONLY with a valid JSON object.
No explanations, no markdown, no extra text — just the JSON.

═══ FEATURE TO ANALYZE ═══
Title: {title}
Description: {desc if desc else "(no description provided)"}

═══ STRATEGIC BUSINESS CONTEXT ═══
{context if context else "(no strategic context configured)"}

{_SCORING_RUBRIC}

Place THIS story on each band by what its text actually says. Do not default to
the middle of the scale: if the story clearly belongs to a low or a high band,
score it there.

═══ DATA IMPUTATION for missing metrics: {missing} ═══
{_IMPUTATION_RULES}

═══ REQUIRED JSON OUTPUT ═══
{{
    "innovation_score": <integer 0-10>,
    "risk_adjustment_score": <integer 0-10>,
    "semantic_value_score": <integer 0-10>,
    "ai_justification": "<2–3 sentences in Brazilian Portuguese explaining the scores>",
    "imputed_metrics": {{
        "<metric_name>": <value>
    }}
}}"""


# Mesmos limites pedidos no prompt. O modelo estoura a faixa de vez em quando
# (já devolveu strategic_alignment=11), e `fuse_scores` usa strategic_alignment CRU
# como motor E — fora de 0–10 ele desloca a escala inteira da fusão.
_IMPUTATION_BOUNDS = {
    "reach":               (100, 10000),
    "impact":              (1, 10),
    "confidence":          (0, 100),
    "effort_story_points": (1, 21),
    "job_size":            (1, 21),
    "business_value":      (1, 10),
    "time_criticality":    (1, 10),
    "risk_reduction":      (1, 10),
    "strategic_alignment": (1, 10),
}


def _default_for(metric: str) -> int:
    """Mesmo valor conservador usado em `_fallback_result`."""
    return 3 if metric in ("effort_story_points", "job_size") else 5


def _clamp_imputed(imputed: dict, missing: list[str]) -> dict:
    """Mantém cada métrica imputada dentro da faixa pedida e COMPLETA as que o modelo
    esqueceu. Contrato do Data Imputation: todo campo que entrou em `missing` sai com
    valor utilizável — deixar None faz `fuse_scores` quebrar na multiplicação (o
    `.get(chave, default)` de lá não cobre chave presente com None)."""
    out = {}
    for key, value in imputed.items():
        bounds = _IMPUTATION_BOUNDS.get(key)
        if not bounds:
            out[key] = value          # métrica desconhecida segue crua: _f() coage adiante
            continue
        lo, hi = bounds
        clamped = _clamp(value, lo, hi)
        if clamped != value:
            logger.warning(f"Imputação fora da faixa: {key}={value!r} → {clamped} (limite {lo}–{hi}).")
        out[key] = clamped

    for metric in missing:
        if out.get(metric) is None:
            out[metric] = _default_for(metric)
            logger.warning(f"Imputação ausente para '{metric}' — aplicado padrão conservador {out[metric]}.")
    return out


def _validate_result(raw: dict, missing: list[str]) -> dict:
    """Garante que o resultado do Ollama está dentro dos intervalos esperados."""
    imputed = raw.get("imputed_metrics", {})
    if not isinstance(imputed, dict):
        imputed = {}
    imputed = _clamp_imputed(imputed, missing)
    return {
        "innovation_score":      _clamp(raw.get("innovation_score", 5),      0, 10),
        "risk_adjustment_score": _clamp(raw.get("risk_adjustment_score", 5), 0, 10),
        "semantic_value_score":  _clamp(raw.get("semantic_value_score", 5),  0, 10),
        "ai_justification":      raw.get("ai_justification", "Análise semântica realizada pelo Ollama."),
        "imputed_metrics":       imputed,
    }


def _clamp(value, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return (lo + hi) // 2


def _fallback_result(missing: list[str], title: str = "", error: str = "") -> dict:
    """Resultado conservador padrão quando o Ollama não responde."""
    msg = (
        f"Ollama indisponível ({error[:80]!r}). Valores padrão aplicados."
        if error
        else "Resposta inválida do Ollama. Valores padrão conservadores aplicados."
    )
    logger.warning(f"Fallback aplicado para '{title}'.")
    return {
        "innovation_score":      5,
        "risk_adjustment_score": 5,
        "semantic_value_score":  5,
        "ai_justification":      msg,
        "imputed_metrics": {
            k: (3 if k in ("effort_story_points", "job_size") else 5)
            for k in missing
        },
    }
