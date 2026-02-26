import pandas as pd
from utils.logger import get_logger

logger = get_logger("DataParser")

def excel_to_canonical_json(file_content):
    try:
        df = pd.read_excel(file_content)
        
        mapping = {
            'id': ['id', 'ID', 'Identificador'],
            'title': ['title', 'titulo', 'Título', 'Feature'],
            'description': ['description', 'descricao', 'Descrição', 'Resumo'],
            'reach': ['reach', 'alcance', 'Alcance'],
            'impact': ['impact', 'impacto', 'Impacto'],
            'confidence': ['confidence', 'confiança', 'Confiança'],
            'effort_story_points': ['effort', 'esforço', 'Esforço Dev', 'esforço dev', 'effort_story_points'],
            'business_value': ['business_value', 'valor de negócio', 'Valor de Negócio', 'valor_negocio'],
            'time_criticality': ['time_criticality', 'criticidade', 'Criticidade Tempo', 'criticidade tempo'],
            'risk_reduction': ['risk_reduction', 'redução de risco', 'Redução de Risco', 'reducao_risco'],
            'job_size': ['job_size', 'tamanho_trabalho', 'Esforço Dev', 'esforço dev'], # Pode puxar da mesma coluna de Esforço
            'strategic_alignment': ['strategic_alignment', 'alinhamento', 'Alinhamento Estratégico', 'alinhamento estrategico']
        }

        final_backlog = []
        for _, row in df.iterrows():
            item = {}
            for key, synonyms in mapping.items():
                found_col = next((c for c in df.columns if c.lower().strip() in [s.lower() for s in synonyms]), None)
                val = row[found_col] if found_col else None
                
                # Se for NaN (vazio no Excel), transformamos em None para a IA preencher
                if pd.isna(val):
                    val = None
                    
                item[key] = val if val is not None else (None if key != 'description' else "Sem descrição")
            
            # Se job_size for vazio, mas effort tiver valor, copia um pro outro (são conceitos irmãos)
            if item.get('job_size') is None and item.get('effort_story_points') is not None:
                item['job_size'] = item['effort_story_points']
                
            final_backlog.append(item)
        
        logger.info(f"Parse do Excel concluído. {len(final_backlog)} itens extraídos.")
        return final_backlog
    except Exception as e:
        logger.error(f"Erro no parse do Excel: {str(e)}")
        raise e