def normalize(value, min_val, max_val):
    if max_val == min_val: return 0.5
    return (value - min_val) / (max_val - min_val)

def fuse_scores(data: dict) -> dict:
    weights = data.get("weight_configuration", {})
    w_quant = weights.get("quantitative_weight", 0.4)
    w_sem = weights.get("semantic_weight", 0.4)
    w_strat = weights.get("strategic_weight", 0.2)

    backlog = data.get("backlog", [])
    if not backlog: return data

    raw_quants = [item.get("_raw_quant", 0) for item in backlog]
    min_q, max_q = min(raw_quants), max(raw_quants)

    for item in backlog:
        item["quantitative_score_normalized"] = round(normalize(item.get("_raw_quant", 0), min_q, max_q) * 10, 2)
        
        sem_val = item.get("semantic_value_score", 5)
        inn_val = item.get("innovation_score", 5)
        risk_val = item.get("risk_adjustment_score", 5)
        item["semantic_score_normalized"] = round((sem_val + inn_val + risk_val) / 3, 2)

        strat_align = item.get("strategic_alignment", 5)
        
        final_score = (w_quant * item["quantitative_score_normalized"]) + \
                      (w_sem * item["semantic_score_normalized"]) + \
                      (w_strat * strat_align)
        
        item["final_priority_score"] = round(final_score, 2)
        
        # Detalhamento da Fusão para Transparência
        item["fusion_breakdown"] = f"({w_quant} * {item['quantitative_score_normalized']}) + ({w_sem} * {item['semantic_score_normalized']}) + ({w_strat} * {strat_align})"

    backlog.sort(key=lambda x: x["final_priority_score"], reverse=True)
    
    for idx, item in enumerate(backlog):
        item["priority_rank"] = idx + 1
        score = item["final_priority_score"]
        if score >= 7.5: item["priority_category"] = "Alta"
        elif score >= 5.0: item["priority_category"] = "Média"
        else: item["priority_category"] = "Baixa"

    data["backlog"] = backlog
    return data