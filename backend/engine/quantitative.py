from utils.logger import get_logger

logger = get_logger("QuantEngine")


def _f(val, default: float = 0.0) -> float:
    """Converte qualquer valor (incluindo strings do Ollama) para float de forma segura."""
    try:
        return float(val) if val is not None else default
    except (TypeError, ValueError):
        return default


def calculate_rice(item: dict) -> dict:
    r = _f(item.get("reach", 0))
    i = _f(item.get("impact", 0))
    c = _f(item.get("confidence", 0))
    e = _f(item.get("effort_story_points", 1)) or 1.0
    score = (r * i * c) / e
    return {"r": r, "i": i, "c": c, "e": e, "score": score}


def calculate_wsjf(item: dict) -> dict:
    bv = _f(item.get("business_value", 0))
    tc = _f(item.get("time_criticality", 0))
    rr = _f(item.get("risk_reduction", 0))
    js = _f(item.get("job_size", 1)) or 1.0
    score = (bv + tc + rr) / js
    return {"bv": bv, "tc": tc, "rr": rr, "js": js, "score": score}


def process_quantitative(backlog: list) -> list:
    logger.info("Iniciando processamento quantitativo (RICE/WSJF).")
    for item in backlog:
        rice_data = calculate_rice(item)
        wsjf_data = calculate_wsjf(item)

        item["rice_breakdown"]   = rice_data
        item["wsjf_breakdown"]   = wsjf_data
        item["rice_score"]       = rice_data["score"]
        item["wsjf_score"]       = wsjf_data["score"]

        bv = _f(item.get("business_value", 0))
        sp = _f(item.get("effort_story_points", 1)) or 1.0
        item["value_effort_score"] = bv / sp

        # A normalização por indicador (e o Q = média dos normalizados) acontece em fusion.py,
        # pois o Min-Max depende do backlog inteiro. Média BRUTA aqui seria dominada pelo RICE
        # (milhões) contra WSJF/Value-Effort (unidades) — falha metodológica já corrigida.

    return backlog