import pandas as pd
from utils.logger import get_logger

logger = get_logger("DataParser")


def excel_to_canonical_json(file_content):
    try:
        df = pd.read_excel(file_content)

        mapping = {
            "id":                   ["id", "ID", "Identificador"],
            "title":                ["title", "titulo", "Título", "Feature", "Nome da Feature"],
            "description":          ["description", "descricao", "Descrição", "Resumo", "Descrição detalhada"],
            "reach":                ["reach", "alcance", "Alcance"],
            "impact":               ["impact", "impacto", "Impacto"],
            "confidence":           ["confidence", "confiança", "Confiança", "Confiança %"],
            "effort_story_points":  ["effort", "esforço", "Esforço Dev", "esforço dev",
                                     "effort_story_points", "Story Points", "story points",
                                     "Story Points (Fibonacci)"],
            "business_value":       ["business_value", "valor de negócio", "Valor de Negócio",
                                     "valor_negocio", "Valor de Negócio (1–10)"],
            "time_criticality":     ["time_criticality", "criticidade", "Criticidade Tempo",
                                     "criticidade tempo", "Criticidade Tempo (1–10)"],
            "risk_reduction":       ["risk_reduction", "redução de risco", "Redução de Risco",
                                     "reducao_risco", "Redução de Risco (1–10)"],
            "job_size":             ["job_size", "tamanho_trabalho", "Job Size",
                                     "Job Size (Fibonacci)"],
            "strategic_alignment":  ["strategic_alignment", "alinhamento", "Alinhamento Estratégico",
                                     "alinhamento estrategico", "Alinhamento Estratégico (1–10)"],
        }

        final_backlog = []
        for _, row in df.iterrows():
            item = {}
            for key, synonyms in mapping.items():
                found_col = next(
                    (c for c in df.columns
                     if str(c).lower().strip() in [s.lower() for s in synonyms]),
                    None,
                )
                val = row[found_col] if found_col else None
                if val is not None and pd.isna(val):
                    val = None
                item[key] = val if val is not None else (
                    None if key != "description" else "Sem descrição"
                )

            # Se job_size vazio mas effort preenchido, copia (conceitos irmãos no WSJF)
            if item.get("job_size") is None and item.get("effort_story_points") is not None:
                item["job_size"] = item["effort_story_points"]

            final_backlog.append(item)

        logger.info(f"Parse do Excel concluído. {len(final_backlog)} itens extraídos.")
        return final_backlog

    except Exception as e:
        logger.error(f"Erro no parse do Excel: {str(e)}")
        raise e