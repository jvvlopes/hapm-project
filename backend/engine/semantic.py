import os
import json
import asyncio
from dotenv import load_dotenv
from google import genai
from google.genai import types
from .context_injector import get_strategic_context
from utils.logger import get_logger

load_dotenv()
logger = get_logger("SemanticEngine")

API_KEY = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=API_KEY)
_RESPONSE_CACHE = {}

async def evaluate_semantics(item: dict, retries: int = 3) -> dict:
    feature_title = item.get("title", "")
    feature_desc = item.get("description", "")
    cache_key = f"{feature_title}_{feature_desc}"
    
    if cache_key in _RESPONSE_CACHE:
        return _RESPONSE_CACHE[cache_key]

    strategic_context = get_strategic_context()
    metrics_to_infer = [k for k, v in item.items() if v is None and k not in ['id', 'title', 'description']]

    prompt = f"""
    Analise a funcionalidade de Produto abaixo.
    Título: {feature_title}
    Descrição: {feature_desc}
    Contexto Estratégico de Negócio: {strategic_context}
    
    TAREFA 1: Avaliação Semântica
    Dê notas de 0 a 10 para o nível de Inovação, Risco Técnico e Valor Semântico.
    
    TAREFA 2: Inferência de Dados Faltantes (Data Imputation)
    O PM deixou em branco: {metrics_to_infer}.
    Estime valores realistas:
    - reach: (100 a 10000).
    - impact: (1 a 10).
    - confidence: (0 a 100).
    - effort_story_points / job_size: (Fibonacci: 1, 2, 3, 5, 8, 13, 21).
    - business_value / time_criticality / risk_reduction / strategic_alignment: (1 a 10).
    
    Retorne OBRIGATORIAMENTE JSON:
    {{
        "innovation_score": inteiro,
        "risk_adjustment_score": inteiro,
        "semantic_value_score": inteiro,
        "ai_justification": "texto curto",
        "imputed_metrics": {{ "chave": valor }}
    }}
    """

    for attempt in range(retries):
        try:
            logger.info(f"Chamando Gemini para: {feature_title} (Tentativa {attempt + 1})")
            
            # Usando gemini-1.5-flash que é o cavalo de batalha mais estável
            response = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1 
                ),
            )
            
            result = json.loads(response.text)
            _RESPONSE_CACHE[cache_key] = result
            return result

        except Exception as e:
            logger.error(f"Erro na tentativa {attempt + 1} para {feature_title}: {str(e)}")
            if attempt < retries - 1:
                # Espera exponencial para dar tempo da cota resetar
                wait_time = (attempt + 1) * 5
                await asyncio.sleep(wait_time)
            else:
                # Fallback final se todas as tentativas falharem
                return {
                    "innovation_score": 5, "risk_adjustment_score": 5, "semantic_value_score": 5,
                    "ai_justification": "Erro persistente na API. Valores padronizados aplicados.",
                    "imputed_metrics": {k: (1 if k in ['effort_story_points', 'job_size'] else 5) for k in metrics_to_infer}
                }