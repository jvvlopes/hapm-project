import os
import json
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError
from .context_injector import get_strategic_context
from utils.logger import get_logger

load_dotenv()
logger = get_logger("SemanticEngine")

API_KEY = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=API_KEY)
_RESPONSE_CACHE = {}

def evaluate_semantics(item: dict) -> dict:
    feature_title = item.get("title", "")
    feature_desc = item.get("description", "")
    cache_key = f"{feature_title}_{feature_desc}"
    
    if cache_key in _RESPONSE_CACHE:
        return _RESPONSE_CACHE[cache_key]

    strategic_context = get_strategic_context()
    
    # Identifica quais campos o PM deixou em branco (None)
    metrics_to_infer = [k for k, v in item.items() if v is None and k not in ['id', 'title', 'description']]

    prompt = f"""
    Analise a funcionalidade de Produto abaixo.
    Título: {feature_title}
    Descrição: {feature_desc}
    Contexto Estratégico de Negócio: {strategic_context}
    
    TAREFA 1: Avaliação Semântica
    Dê notas de 0 a 10 para o nível de Inovação, Risco Técnico e Valor Semântico percebido em relação ao contexto da empresa.
    
    TAREFA 2: Inferência de Dados Faltantes (Data Imputation)
    O Product Manager deixou os seguintes campos quantitativos em branco: {metrics_to_infer}.
    Estime um valor realista para eles seguindo as regras rigorosamente:
    - reach: Alcance de usuários/mês (número entre 100 e 10000).
    - impact: Impacto na conversão (1 a 10).
    - confidence: Confiança na estimativa (0 a 100).
    - effort_story_points / job_size: Esforço de desenvolvimento (Use escala Fibonacci: 1, 2, 3, 5, 8, 13 ou 21).
    - business_value / time_criticality / risk_reduction / strategic_alignment: (1 a 10).
    
    Você deve retornar OBRIGATORIAMENTE o seguinte schema JSON:
    {{
        "innovation_score": inteiro,
        "risk_adjustment_score": inteiro,
        "semantic_value_score": inteiro,
        "ai_justification": "Explique em 2 frases a avaliação. Se precisou estimar dados faltantes, avise aqui rapidamente.",
        "imputed_metrics": {{
            // Retorne APENAS as chaves listadas em {metrics_to_infer} com seus respectivos valores numéricos estimados.
        }}
    }}
    """

    try:
        logger.info(f"Chamando Gemini (Semântica + Inferência) para: {feature_title}")
        response = client.models.generate_content(
            model='gemini-2.0-flash',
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
        logger.error(f"Erro na API para {feature_title}: {str(e)}")
        # Fallback neutro e preenchendo as métricas faltantes com valores mínimos de segurança para não quebrar o cálculo
        fallback = {
            "innovation_score": 5, "risk_adjustment_score": 5, "semantic_value_score": 5,
            "ai_justification": "Avaliação neutra. Falha na IA ao inferir dados.",
            "imputed_metrics": {k: (1 if k in ['effort_story_points', 'job_size'] else 5) for k in metrics_to_infer}
        }
        return fallback