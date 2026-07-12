"""
engine/semantic.py
──────────────────────────────────────────────────────────────────────────────
Motor Semântico do HAPM — análise qualitativa via Ollama (Llama3 local).

Responsabilidades:
  1. Avaliar Innovation Score, Risk Score e Semantic Value Score de cada feature.
  2. Data Imputation: inferir métricas quantitativas deixadas em branco pelo PO.
  3. Injetar contexto estratégico e aprendizados de sprints anteriores no prompt.
──────────────────────────────────────────────────────────────────────────────
"""
from .context_injector import get_strategic_context
from utils.logger import get_logger
from utils.ollama_client import generate_json, safe_parse_json

logger = get_logger("SemanticEngine")

# Cache em memória para evitar rechamadas na mesma sessão
_RESPONSE_CACHE: dict[str, dict] = {}


# ─── Interface pública ─────────────────────────────────────────────────────────

async def evaluate_semantics(item: dict) -> dict:
    """
    Avalia semanticamente uma feature do backlog usando o Ollama local.

    Args:
        item: Feature com campos 'title', 'description' e métricas (podem ser None).

    Returns:
        dict com:
          - innovation_score (0–10)
          - risk_adjustment_score (0–10)
          - semantic_value_score (0–10)
          - ai_justification (str)
          - imputed_metrics (dict com os valores inferidos pela IA)
    """
    feature_title = item.get("title", "").strip()
    feature_desc  = item.get("description", "").strip()
    cache_key     = f"{feature_title}::{feature_desc}"

    if cache_key in _RESPONSE_CACHE:
        logger.info(f"[Cache HIT] Reutilizando análise para: '{feature_title}'")
        return _RESPONSE_CACHE[cache_key]

    strategic_context  = get_strategic_context()
    metrics_to_infer   = _find_missing_metrics(item)

    prompt = _build_prompt(feature_title, feature_desc, strategic_context, metrics_to_infer)

    try:
        logger.info(f"[Ollama] Analisando semanticamente: '{feature_title}'")
        raw      = await generate_json(prompt, temperature=0.1, timeout=120.0, max_tokens=512)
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


# ─── Helpers privados ──────────────────────────────────────────────────────────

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
{context}

═══ YOUR TASKS ═══

TASK 1 — Semantic Scoring (integer 0–10 each):
- innovation_score: How innovative and differentiating is this feature?
- risk_adjustment_score: Technical risk level (10 = very high, 0 = trivial)
- semantic_value_score: Business/user value inferred from the description

TASK 2 — Data Imputation for missing metrics: {missing}
Estimate realistic values using these constraints:
  reach              → integer 100–10000 (users impacted)
  impact             → integer 1–10
  confidence         → integer 0–100 (percentage)
  effort_story_points → Fibonacci ONLY: 1, 2, 3, 5, 8, 13, 21
  job_size           → Fibonacci ONLY: 1, 2, 3, 5, 8, 13, 21
  business_value     → integer 1–10
  time_criticality   → integer 1–10
  risk_reduction     → integer 1–10
  strategic_alignment → integer 1–10 (cross-reference with the strategic context)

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


def _validate_result(raw: dict, missing: list[str]) -> dict:
    """Garante que o resultado do Ollama está dentro dos intervalos esperados."""
    return {
        "innovation_score":      _clamp(raw.get("innovation_score", 5),      0, 10),
        "risk_adjustment_score": _clamp(raw.get("risk_adjustment_score", 5), 0, 10),
        "semantic_value_score":  _clamp(raw.get("semantic_value_score", 5),  0, 10),
        "ai_justification":      raw.get("ai_justification", "Análise semântica realizada pelo Ollama."),
        "imputed_metrics":       raw.get("imputed_metrics", {}),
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