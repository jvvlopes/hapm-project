"""
engine/estimation.py
──────────────────────────────────────────────────────────────────────────────
Motor de Sugestão de Estimativa do HAPM — apoio ao Planning Poker via Ollama.

Para cada história da sprint, sugere horas de trabalho com base em histórias
semanticamente similares já concluídas (sprints fechadas com actual_hours),
permitindo a comparação metodológica equipe × IA × real.
──────────────────────────────────────────────────────────────────────────────
"""
from utils.logger import get_logger
from utils.ollama_client import generate_json, safe_parse_json

logger = get_logger("EstimationEngine")

MAX_HISTORY_ITEMS = 30   # limita o prompt para não estourar contexto do modelo local


def _to_float(value):
    """Coerção segura: o Ollama pode retornar número como string, int ou float."""
    try:
        v = float(value)
        return v if v >= 0 else None
    except (TypeError, ValueError):
        return None


def _build_prompt(title: str, desc: str, history_block: str) -> str:
    return f"""You are an experienced Agile estimation assistant for a software team.
Your task is to suggest how many WORK HOURS the story below will take to complete,
based ONLY on semantically similar stories the team has already completed.
Respond ONLY with a valid JSON object. No explanations, no markdown, no extra text.

═══ STORY TO ESTIMATE ═══
Title: {title}
Description: {desc if desc else "(no description provided)"}

═══ COMPLETED STORIES FROM PAST SPRINTS (title: description → real hours spent) ═══
{history_block}

═══ RULES ═══
- Base the estimate on the completed stories most similar to the story above.
- similar_items must contain ONLY titles copied from the list above (max 3).
- suggested_hours must be a positive number (may be fractional, e.g. 6.5).

═══ REQUIRED JSON OUTPUT ═══
{{
    "suggested_hours": <number>,
    "similar_items": ["<title from the list>", "..."],
    "justification": "<1-2 sentences in Brazilian Portuguese explaining the estimate>"
}}"""


async def suggest_hours(story: dict, history: list[dict]) -> dict:
    """
    Sugere horas para uma história com base no histórico de itens concluídos.

    Args:
        story:   dict com 'title' e 'description'.
        history: lista de dicts com 'title', 'description' e 'actual_hours'.

    Returns:
        dict com suggested_hours (float | None), similar_items (list[str]) e justification (str).
    """
    title = (story.get("title") or "").strip()
    desc  = (story.get("description") or "").strip()

    history_block = "\n".join(
        f"- {h['title']}: {(h.get('description') or '')[:150]} → {h['actual_hours']}h"
        for h in history[:MAX_HISTORY_ITEMS]
    )

    try:
        logger.info(f"[Ollama] Sugerindo estimativa para: '{title}' ({len(history)} itens no histórico)")
        raw    = await generate_json(_build_prompt(title, desc, history_block),
                                     temperature=0.1, timeout=120.0, max_tokens=512)
        parsed = safe_parse_json(raw)

        hours = _to_float(parsed.get("suggested_hours"))
        if hours is None:
            logger.warning(f"Ollama não retornou horas válidas para '{title}'.")
            return {"suggested_hours": None, "similar_items": [],
                    "justification": "A IA não conseguiu produzir uma sugestão válida para esta história."}

        similar = [str(s) for s in parsed.get("similar_items", []) if s][:3]
        return {
            "suggested_hours": round(hours, 1),
            "similar_items":   similar,
            "justification":   str(parsed.get("justification", "")).strip()
                                or "Sugestão baseada em histórias similares do histórico.",
        }

    except ConnectionError as e:
        logger.error(f"Ollama indisponível ao sugerir '{title}': {e}")
        return {"suggested_hours": None, "similar_items": [],
                "justification": "Ollama indisponível — sugestão não gerada."}
    except Exception as e:
        logger.error(f"Erro inesperado ao sugerir '{title}': {e}")
        return {"suggested_hours": None, "similar_items": [],
                "justification": "Erro inesperado ao gerar a sugestão."}
