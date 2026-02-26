from utils.logger import get_logger

logger = get_logger("QuantEngine")

def calculate_rice(item: dict) -> dict:
    r = item.get("reach", 0)
    i = item.get("impact", 0)
    c = item.get("confidence", 0)
    e = item.get("effort_story_points", 1) or 1
    score = (r * i * c) / e
    return {"r": r, "i": i, "c": c, "e": e, "score": score}

def calculate_wsjf(item: dict) -> dict:
    bv = item.get("business_value", 0)
    tc = item.get("time_criticality", 0)
    rr = item.get("risk_reduction", 0)
    js = item.get("job_size", 1) or 1
    score = (bv + tc + rr) / js
    return {"bv": bv, "tc": tc, "rr": rr, "js": js, "score": score}

def process_quantitative(backlog: list) -> list:
    logger.info("Iniciando processamento quantitativo (RICE/WSJF).")
    for item in backlog:
        rice_data = calculate_rice(item)
        wsjf_data = calculate_wsjf(item)
        
        item["rice_breakdown"] = rice_data
        item["wsjf_breakdown"] = wsjf_data
        
        item["rice_score"] = rice_data["score"]
        item["wsjf_score"] = wsjf_data["score"]
        
        ve_score = item.get("business_value", 0) / (item.get("effort_story_points", 1) or 1)
        item["value_effort_score"] = ve_score
        
        item["_raw_quant"] = (item["rice_score"] + item["wsjf_score"] + item["value_effort_score"]) / 3
    return backlog