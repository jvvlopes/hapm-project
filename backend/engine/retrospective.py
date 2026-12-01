"""
engine/retrospective.py
──────────────────────────────────────────────────────────────────────────────
Motor de Retrospectiva do HAPM — Scrum Master IA via Ollama (Llama3 local).

Responsabilidades:
  1. Analisar discrepâncias Planejado vs Realizado (delta de story points).
  2. Gerar perguntas reflexivas para provocar a equipe.
  3. Produzir uma "Diretriz de Calibragem" que será salva no SQLite e
     injetada no próximo ciclo de Planning (Ciclo de Aprendizado Contínuo).

DIRETRIZ DE CALIBRAGEM — por que o sentido é calculado em código
──────────────────────────────────────────────────────────────
Deixado a cargo do modelo, o llama3 invertia o sentido ("superestima" com o real
ACIMA do estimado), copiava trechos do modelo do prompt ("calculado a partir dos
delta_pct") e propunha valores fracionários para escalas inteiras. Agora:
  1. `_compute_deltas()` calcula o sentido agregado e uma frase pronta, inequívoca;
  2. o prompt recebe essa frase como verdade e proíbe contradizê-la;
  3. `_directive_problems()` valida o texto gerado; reprovado, ele é gerado de novo
     uma vez e, se reprovar outra vez, entra `_deterministic_directive()`, montada só
     com os dados calculados.
──────────────────────────────────────────────────────────────────────────────
"""
import json
import re

from utils.logger import get_logger
from utils.ollama_client import generate_json, safe_parse_json

logger = get_logger("RetroEngine")

SUB, SUPER, BALANCED, NO_DATA = "subestima", "superestima", "equilibrada", "sem_dados"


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
          - directive_source → "ai" | "ai_retry" | "deterministic"
          - deviation_summary → sentido agregado calculado em código
    """
    logger.info(f"Iniciando análise de Retrospectiva com {len(sprint_data)} features…")

    analysis = _compute_deltas(sprint_data)
    summary  = analysis["summary"]
    prompt   = _build_prompt(analysis)
    logger.info(f"[Retro] Sentido calculado: {summary['sentence']}")

    try:
        logger.info("[Ollama] Gerando análise da Retrospectiva (Scrum Master IA)…")
        parsed = safe_parse_json(await generate_json(prompt, temperature=0.3, timeout=180.0, max_tokens=1024))

        if not parsed:
            logger.warning("Ollama retornou JSON vazio na Retrospectiva.")
            return _fallback_retro(analysis)

        directive = str(parsed.get("ai_learnings_for_next_sprint") or "").strip()
        problems  = _directive_problems(directive, summary)
        source    = "ai"

        if problems:
            logger.warning(f"[Retro] Diretriz reprovada ({'; '.join(problems)}) — gerando de novo.")
            source = "ai_retry"
            try:
                retry = safe_parse_json(await generate_json(
                    _build_retry_prompt(prompt, directive, problems),
                    temperature=0.3, timeout=180.0, max_tokens=1024))
            except Exception as e:   # a primeira resposta já trouxe perguntas e melhorias
                logger.warning(f"[Retro] Segunda geração falhou ({e}).")
                retry = {}
            directive = str((retry or {}).get("ai_learnings_for_next_sprint") or "").strip()
            problems  = _directive_problems(directive, summary)
            if problems:
                logger.warning(f"[Retro] Diretriz reprovada de novo ({'; '.join(problems)}) — "
                               "usando texto determinístico montado a partir dos dados.")
                directive, source = _deterministic_directive(analysis), "deterministic"

        result = {
            "retro_questions": parsed.get("retro_questions", _default_questions()),
            "process_improvements": parsed.get(
                "process_improvements",
                "Revise os critérios de estimativa focando nas features de maior divergência."
            ),
            "ai_learnings_for_next_sprint": directive,
            "directive_source": source,
            "deviation_summary": summary,
        }

        logger.info(f"[Retro OK] Diretriz ({source}): '{directive[:80]}…'")
        return result

    except ConnectionError as e:
        logger.error(f"Ollama indisponível para Retrospectiva: {e}")
        return _fallback_retro(analysis, error=str(e))
    except Exception as e:
        logger.error(f"Erro inesperado na Retrospectiva: {e}")
        return _fallback_retro(analysis, error=str(e))


# ─── Desvios e sentido agregado ────────────────────────────────────────────────

def _compute_deltas(sprint_data: list[dict]) -> dict:
    """
    Calcula a variação percentual entre esforço estimado e real por história e o
    SENTIDO AGREGADO da sprint. Histórias ordenadas por maior discrepância (os casos
    mais críticos ficam no topo do prompt).

    Returns:
        {"stories": [...], "summary": {direction, over, under, total, mean_pct,
                                       top_feature, top_pct, sentence}}
    """
    stories = []
    for f in sprint_data:
        estimated = float(f.get("estimated") or 0)
        actual    = float(f.get("actual")    or 0)
        pct = round(((actual - estimated) / estimated) * 100) if estimated > 0 else None
        stories.append({
            "feature":   f.get("title", "N/A"),
            "estimated": estimated,
            "actual":    actual,
            "pct":       pct,                       # inteiro: nada de fração no prompt
            "overrun":   actual > estimated,
            "feedback":  f.get("feedback", "Sem feedback."),
        })
    stories.sort(key=lambda x: abs(x["actual"] - x["estimated"]), reverse=True)
    return {"stories": stories, "summary": _summarize_direction(stories)}


def _summarize_direction(stories: list[dict]) -> dict:
    measured = [s for s in stories if s["pct"] is not None]
    over  = [s for s in measured if s["actual"] > s["estimated"]]
    under = [s for s in measured if s["actual"] < s["estimated"]]
    total = len(measured)

    if total == 0:
        direction, group = NO_DATA, []
    elif len(over) > len(under):
        direction, group = SUB, over
    elif len(under) > len(over):
        direction, group = SUPER, under
    else:
        direction, group = BALANCED, []

    mean_pct = round(sum(abs(s["pct"]) for s in group) / len(group)) if group else 0
    top = max(group, key=lambda s: abs(s["pct"])) if group else None

    if direction == SUB:
        sentence = (f"O real ficou ACIMA do estimado em {len(over)} de {total} histórias "
                    f"(em média {mean_pct}% acima nessas histórias): a equipe SUBESTIMA o esforço.")
    elif direction == SUPER:
        sentence = (f"O real ficou ABAIXO do estimado em {len(under)} de {total} histórias "
                    f"(em média {mean_pct}% abaixo nessas histórias): a equipe SUPERESTIMA o esforço.")
    elif direction == BALANCED:
        sentence = (f"O real ficou acima do estimado em {len(over)} e abaixo em {len(under)} de {total} "
                    "histórias: não há tendência predominante de erro de estimativa.")
    else:
        sentence = "Nenhuma história tinha esforço estimado: não há como calcular o sentido do desvio."

    return {"direction": direction, "over": len(over), "under": len(under), "total": total,
            "mean_pct": mean_pct, "top_feature": top["feature"] if top else None,
            "top_pct": abs(top["pct"]) if top else None, "sentence": sentence}


# ─── Validação da diretriz ─────────────────────────────────────────────────────

# Identificadores e jargão interno que não podem chegar ao texto lido pela equipe
_INTERNAL_TERMS = ("delta", "risk_adjustment", "_score", "estimated_sp", "actual_sp",
                   "overrun", "underrun", "json")
_SNAKE_CASE     = re.compile(r"\b[a-z]+_[a-z0-9_]+\b", re.IGNORECASE)
# Trechos do modelo de estrutura do prompt (atual e anterior) e metalinguagem de cálculo
_TEMPLATE_FRAGMENTS = ("[", "]", "subestima/superestima", "superestima/subestima",
                       "padrão identificado", "calculado a partir", "calculado com base",
                       "derivada do padrão", "ação de calibragem", "placeholder")
# Número fracionário que não é percentual (escalas do HAPM são inteiras)
_FRACTION = re.compile(r"\d+[.,]\d+(?!\s*%)")


def _directive_problems(text: str, summary: dict) -> list[str]:
    """Lista os motivos para reprovar a diretriz. Vazia = aprovada."""
    if not text:
        return ["empty directive"]
    low = text.lower()
    problems = []

    says_sub, says_super = "subestim" in low, "superestim" in low
    direction = summary["direction"]
    if direction == SUB and (says_super or not says_sub):
        problems.append("direction contradicts the data: the team UNDERESTIMATES (write 'subestima')")
    elif direction == SUPER and (says_sub or not says_super):
        problems.append("direction contradicts the data: the team OVERESTIMATES (write 'superestima')")
    elif direction == BALANCED and says_sub != says_super:
        problems.append("the data shows no predominant direction, but the text claims one")

    internal = sorted({t for t in _INTERNAL_TERMS if t in low} | set(_SNAKE_CASE.findall(text)))
    if internal:
        problems.append(f"mentions internal field names or jargon: {internal}")

    copied = [frag for frag in _TEMPLATE_FRAGMENTS if frag in low]
    if copied:
        problems.append(f"copies prompt template or calculation meta-language: {copied}")

    fractions = _FRACTION.findall(text)
    if fractions:
        problems.append(f"fractional values for integer scales: {fractions}")
    return problems


def _deterministic_directive(analysis: dict) -> str:
    """Diretriz montada só com os dados calculados — usada quando o modelo falha duas vezes."""
    s = analysis["summary"]
    if s["direction"] == SUB:
        return (f"A equipe subestima o esforço: o real ficou acima do estimado em {s['over']} de "
                f"{s['total']} histórias, em média {s['mean_pct']}% acima nessas histórias, com o maior "
                f"desvio em '{s['top_feature']}'. Na próxima priorização, trate histórias semelhantes "
                "como de maior risco técnico e esforço.")
    if s["direction"] == SUPER:
        return (f"A equipe superestima o esforço: o real ficou abaixo do estimado em {s['under']} de "
                f"{s['total']} histórias, em média {s['mean_pct']}% abaixo nessas histórias, com o maior "
                f"desvio em '{s['top_feature']}'. Na próxima priorização, considere que histórias "
                "semelhantes tendem a exigir menos esforço do que o previsto.")
    if s["direction"] == BALANCED:
        return (f"As estimativas da equipe ficaram equilibradas: o real ficou acima do estimado em "
                f"{s['over']} e abaixo em {s['under']} de {s['total']} histórias. Mantenha os critérios "
                "atuais de risco e esforço na próxima priorização.")
    return "Sem esforço estimado registrado nesta sprint: mantenha os critérios atuais na próxima priorização."


# ─── Prompts ───────────────────────────────────────────────────────────────────

def _prompt_rows(stories: list[dict]) -> list[dict]:
    """Dados das histórias com chaves em português legível — sem identificadores
    com sublinhado que o modelo tende a repetir no texto final."""
    return [{
        "história":              s["feature"],
        "estimado (SP)":         s["estimated"],
        "real (SP)":             s["actual"],
        "desvio":                (f"{s['pct']:+d}%" if s["pct"] is not None else "sem estimativa"),
        "real acima do estimado": s["overrun"],
        "comentário da equipe":  s["feedback"],
    } for s in stories]


def _build_prompt(analysis: dict) -> str:
    summary = analysis["summary"]
    return f"""You are a Senior Agile Coach and Scrum Master with 10+ years of experience.
Analyze the Sprint retrospective data below and respond ONLY with a valid JSON object.
No markdown, no explanations — just JSON.

═══ SPRINT RETROSPECTIVE DATA (sorted by biggest discrepancy) ═══
{json.dumps(_prompt_rows(analysis["stories"]), indent=2, ensure_ascii=False)}

═══ COMPUTED DIRECTION — AUTHORITATIVE ═══
{summary["sentence"]}
This sentence was computed from the data above and is correct by definition.
Real effort ABOVE the estimate means the team UNDERESTIMATES ("subestima").
Real effort BELOW the estimate means the team OVERESTIMATES ("superestima").

═══ ANALYSIS GUIDELINES ═══
- desvio above +50%  → severe underestimation (red flag)
- desvio below -30%  → significant overestimation
- "comentário da equipe" → qualitative team perception of blockers
- Look for PATTERNS across the stories (e.g., integrations, data migration, reports)

═══ YOUR TASKS ═══
1. Generate exactly 3 reflexive questions in Brazilian Portuguese to provoke team growth
2. Write concise, actionable process improvement recommendations in Brazilian Portuguese
3. Write a SHORT AI calibration directive in Brazilian Portuguese (1–2 sentences max).
   It will be INJECTED into the AI's context for the NEXT sprint Planning. It must:
   - state the SAME direction as the computed sentence above, using the verb it gives
     ("subestima" or "superestima"); never the opposite. If the computed sentence says
     there is no predominant direction, say the estimates were balanced;
   - name the kind of story where the deviation shows and cite by title the story
     with the largest deviation in the data;
   - quote only percentages that appear in the data or in the computed sentence,
     as whole numbers;
   - end with ONE calibration action described in words (for instance, treating
     similar stories as riskier or larger), never as a numeric score value.
   STRICT RULES for the directive:
   - It is FINAL TEXT addressed to the team. Never mention field names, keys of the
     data above, identifiers with underscores, or the word "delta".
   - Never describe how numbers were obtained (no "calculado a partir de",
     "com base nos dados" or similar meta-language) and never use square brackets.
   - Never write decimal numbers: every scale in this tool uses whole numbers.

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


def _build_retry_prompt(prompt: str, rejected: str, problems: list[str]) -> str:
    reasons = "\n".join(f"- {p}" for p in problems)
    return f"""{prompt}

═══ YOUR PREVIOUS DIRECTIVE WAS REJECTED ═══
Rejected text: {rejected or "(empty)"}
Problems found:
{reasons}
Answer again with the same JSON structure, rewriting "ai_learnings_for_next_sprint"
so that it fixes every problem above and follows every rule for the directive."""


def _default_questions() -> list[str]:
    return [
        "Quais tarefas apresentaram maior diferença entre estimativa e execução real, e por quê?",
        "Existe algum padrão técnico (integrações, banco de dados, dependências) que sistematicamente subestimamos?",
        "Como podemos melhorar a granularidade das descrições das features para obter estimativas mais precisas?",
    ]


def _fallback_retro(analysis: dict, error: str = "") -> dict:
    """Gera retrospectiva de fallback com análise matemática básica (sem IA)."""
    questions      = _default_questions()
    improvements   = "Realize a análise manual das discrepâncias identificadas."

    if error:
        improvements = f"Ollama temporariamente indisponível ({error[:60]}). {improvements}"

    # Mesmo sem IA, gera um insight básico pelo maior overrun encontrado
    overruns = [s for s in analysis["stories"] if s.get("overrun") and s["pct"] is not None]
    if overruns:
        top = overruns[0]
        improvements = (
            f"Atenção: '{top['feature']}' teve overrun de {top['pct']:+d}%. "
            f"Revise os critérios de estimativa para features similares. {improvements}"
        )

    return {
        "retro_questions":               questions,
        "process_improvements":          improvements,
        "ai_learnings_for_next_sprint":  "",
        "directive_source":              "none",
        "deviation_summary":             analysis["summary"],
    }
