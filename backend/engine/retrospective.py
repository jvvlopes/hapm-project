import os
import json
from google import genai
from google.genai import types
from utils.logger import get_logger

logger = get_logger("RetroEngine")
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

async def analyze_sprint_retro(sprint_data: dict) -> dict:
    """
    Analisa os dados da retrospectiva (Planejado vs Real) e gera insights e lições.
    """
    prompt = f"""
    Atue como um Agile Coach Sênior e Scrum Master.
    Abaixo estão os dados de planejamento e execução de uma Sprint:
    
    {json.dumps(sprint_data, indent=2)}
    
    Analise a discrepância entre o 'estimated_effort' (planejado) e o 'actual_effort' (executado), junto com o feedback da equipe.
    
    Retorne OBRIGATORIAMENTE um JSON com esta estrutura:
    {{
        "retro_questions": [
            "Pergunta reflexiva 1 baseada nas maiores discrepâncias",
            "Pergunta reflexiva 2 sobre melhoria de processo"
        ],
        "process_improvements": "Texto curto com recomendações claras para a equipe melhorar as estimativas.",
        "ai_learnings_for_next_sprint": "Diretriz curta (max 2 frases) para a IA usar na próxima priorização (ex: 'A equipe tende a subestimar tarefas de banco de dados. Aumente o rigor de risco nelas.')"
    }}
    """
    try:
        response = client.models.generate_content(
            model='gemini-1.5-flash',
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.3),
        )
        return json.loads(response.text)
    except Exception as e:
        logger.error(f"Erro ao gerar Retrospectiva IA: {e}")
        return {"retro_questions": ["Como podemos melhorar?"], "process_improvements": "Falha na IA.", "ai_learnings_for_next_sprint": ""}