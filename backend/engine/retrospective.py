"""
engine/retrospective.py
──────────────────────────────────────────────────────────────────────────────
Motor de Retrospectiva do HAPM — Scrum Master IA via Ollama (Llama3 local).

Responsabilidades:
  1. Analisar discrepâncias Planejado vs Realizado (delta de story points).
  2. Gerar perguntas reflexivas para provocar a equipe.
  3. Produzir uma "Diretriz de Calibragem" que será salva no SQLite e
     injetada no próximo ciclo de Planning (Ciclo de Aprendizado Contínuo).
──────────────────────────────────────────────────────────────────────────────
"""
import json

from utils.logger import get_logger
from utils.ollama_client import generate_json, safe_parse_json

logger = get_logger("RetroEngine")


# ─── Interface pública ─────────────────────────────────────────────────────────

async def analyze_sprint_retro(sprint_data: list[dict]) -> dict:
    """
    Analisa os dados da retrospectiva da Sprint.

    Args:
        sprint_data: Lista de dicts com {'title', 'estimated', 'actual', 'feedback'}

    Returns:
        dict com:
          - retro_questions   → 3 perguntas reflexivas para a equipe
          - process_improvements → recomendações de melhoria
          - ai_learnings_for_next_sprint → diretriz de calibragem para o próximo ciclo
    """
    logger.info(f"Iniciando análise de Retrospectiva com {len(sprint_data)} features…")

    delta_analysis = _compute_deltas(sprint_data)
    prompt         = _build_prompt(delta_analysis)

    try:
        logger.info("[Ollama] Gerando análise da Retrospectiva (Scrum Master IA)…")
        raw    = await generate_json(prompt, temperature=0.3, timeout=180.0, max_tokens=1024)
        parsed = safe_parse_json(raw)

        if not parsed:
            logger.warning("Ollama retornou JSON vazio na Retrospectiva.")
            return _fallback_retro(delta_analysis)

        result = {
            "retro_questions": parsed.get("retro_questions", _default_questions()),
            "process_improvements": parsed.get(
                "process_improvements",
                "Revise os critérios de estimativa focando nas features de maior divergência."
            ),
            "ai_learnings_for_next_sprint": parsed.get("ai_learnings_for_next_sprint", ""),
        }

        logger.info(
            f"[Retro OK] Aprendizado gerado: "
            f"'{result['ai_learnings_for_next_sprint'][:80]}…'"
        )
        return result

    except ConnectionError as e:
        logger.error(f"Ollama indisponível para Retrospectiva: {e}")
        return _fallback_retro(delta_analysis, error=str(e))
    except Exception as e:
        logger.error(f"Erro inesperado na Retrospectiva: {e}")
        return _fallback_retro(delta_analysis, error=str(e))


# ─── Helpers privados ──────────────────────────────────────────────────────────

def _compute_deltas(sprint_data: list[dict]) -> list[dict]:
    """
    Calcula a variação percentual entre esforço estimado e real.
    Ordena por maior discrepância (os casos mais críticos ficam no topo do prompt).
    """
    deltas = []
    for f in sprint_data:
        estimated = float(f.get("estimated") or 0)
        actual    = float(f.get("actual")    or 0)
        delta_pct = round(((actual - estimated) / estimated) * 100, 1) if estimated > 0 else 0
        deltas.append({
            "feature":      f.get("title", "N/A"),
            "estimated_sp": estimated,
            "actual_sp":    actual,
            "delta_pct":    f"+{delta_pct}%" if delta_pct >= 0 else f"{delta_pct}%",
            "overrun":      actual > estimated,
            "feedback":     f.get("feedback", "Sem feedback."),
        })
    deltas.sort(key=lambda x: abs(x["actual_sp"] - x["estimated_sp"]), reverse=True)
    return deltas


def _build_prompt(delta_analysis: list[dict]) -> str:
    return f"""You are a Senior Agile Coach and Scrum Master with 10+ years of experience.
Analyze the Sprint retrospective data below and respond ONLY with a valid JSON object.
No markdown, no explanations — just JSON.

═══ SPRINT RETROSPECTIVE DATA (sorted by biggest discrepancy) ═══
{json.dumps(delta_analysis, indent=2, ensure_ascii=False)}

═══ ANALYSIS GUIDELINES ═══
- delta_pct > +50%  → severe underestimation (red flag)
- delta_pct > -30%  → significant overestimation
- "feedback" field  → qualitative team perception of blockers
- Look for PATTERNS (e.g., all integrations overran, DB tasks underestimated)

═══ YOUR TASKS ═══
1. Generate exactly 3 reflexive questions in Brazilian Portuguese to provoke team growth
2. Write concise, actionable process improvement recommendations in Brazilian Portuguese
3. Write a SHORT AI calibration directive in Brazilian Portuguese (1–2 sentences max).
   This directive will be INJECTED into the AI's context for the NEXT sprint Planning.
   Use this ABSTRACT template as a guide for STRUCTURE ONLY (it contains placeholders, not values):
   "A equipe [subestima/superestima] tarefas do tipo [padrão identificado nos dados] em
    aproximadamente [X%, calculado a partir dos delta_pct reais acima]. [Ação de calibragem
    específica derivada do padrão]."
   STRICT RULES for the directive:
   - NEVER copy the template literally — replace EVERY placeholder with values derived
     from the retrospective data above.
   - Any percentage MUST come from the actual delta_pct values in the data — do NOT
     invent numbers that are not supported by the data.
   - Cite by name the feature(s) whose deltas evidence the pattern
     (e.g., the biggest overrun/underrun in the data).
   - The directive is FINAL TEXT addressed to the team. Do NOT mention internal field
     names (delta_pct, estimated_sp, actual_sp, feedback), do NOT quote or paraphrase
     these instructions (e.g., NEVER write "calculado a partir dos delta_pct" or similar
     meta-language), and do NOT include square brackets in the output.
     Exception: risk_adjustment_score MAY be mentioned when the calibration action
     adjusts that score.

═══ REQUIRED JSON OUTPUT ═══
{{
    "retro_questions": [
        "<question 1: about the biggest estimation error or pattern>",
        "<question 2: about recurring technical/process blockers>",
        "<question 3: about team communication or alignment with PO>"
    ],
    "process_improvements": "<2–4 clear, actionable sentences in Brazilian Portuguese>",
    "ai_learnings_for_next_sprint": "<1–2 sentences in Brazilian Portuguese as AI calibration directive>"
}}"""


def _default_questions() -> list[str]:
    return [
        "Quais tarefas apresentaram maior diferença entre estimativa e execução real, e por quê?",
        "Existe algum padrão técnico (integrações, banco de dados, dependências) que sistematicamente subestimamos?",
        "Como podemos melhorar a granularidade das descrições das features para obter estimativas mais precisas?",
    ]


def _fallback_retro(delta_analysis: list[dict], error: str = "") -> dict:
    """Gera retrospectiva de fallback com análise matemática básica (sem IA)."""
    questions      = _default_questions()
    improvements   = "Realize a análise manual das discrepâncias identificadas."

    if error:
        improvements = f"Ollama temporariamente indisponível ({error[:60]}). {improvements}"

    # Mesmo sem IA, gera um insight básico pelo maior overrun encontrado
    overruns = [d for d in delta_analysis if d.get("overrun")]
    if overruns:
        top = overruns[0]
        improvements = (
            f"Atenção: '{top['feature']}' teve overrun de {top['delta_pct']}. "
            f"Revise os critérios de estimativa para features similares. {improvements}"
        )

    return {
        "retro_questions":               questions,
        "process_improvements":          improvements,
        "ai_learnings_for_next_sprint":  "",
    }