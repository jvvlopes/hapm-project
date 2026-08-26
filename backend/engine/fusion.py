from .quantitative import _f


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

    # Cada indicador é normalizado SEPARADAMENTE (Min-Max 0–10) sobre o backlog antes da média:
    # RICE gera milhões, WSJF/Value-Effort geram unidades — média bruta seria ~100% RICE.
    rice_vals = [item.get("rice_score", 0) for item in backlog]
    wsjf_vals = [item.get("wsjf_score", 0) for item in backlog]
    ve_vals   = [item.get("value_effort_score", 0) for item in backlog]
    rice_min, rice_max = min(rice_vals), max(rice_vals)
    wsjf_min, wsjf_max = min(wsjf_vals), max(wsjf_vals)
    ve_min,   ve_max   = min(ve_vals),   max(ve_vals)

    for item in backlog:
        item["rice_norm"] = round(normalize(item.get("rice_score", 0), rice_min, rice_max) * 10, 2)
        item["wsjf_norm"] = round(normalize(item.get("wsjf_score", 0), wsjf_min, wsjf_max) * 10, 2)
        item["ve_norm"]   = round(normalize(item.get("value_effort_score", 0), ve_min, ve_max) * 10, 2)
        item["quantitative_score_normalized"] = round((item["rice_norm"] + item["wsjf_norm"] + item["ve_norm"]) / 3, 2)

        sem_val = item.get("semantic_value_score", 5)
        inn_val = item.get("innovation_score", 5)
        risk_val = item.get("risk_adjustment_score", 5)
        item["semantic_score_normalized"] = round((sem_val + inn_val + risk_val) / 3, 2)

        # `.get(chave, 5)` NÃO protege aqui: a chave existe com None quando o PO deixou
        # em branco e a IA não imputou. _f() cobre None, string e ausência (regra crítica nº 2).
        strat_align = _f(item.get("strategic_alignment"), 5.0)
        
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