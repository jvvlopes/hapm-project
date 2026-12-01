"""Unit checks (no LLM, no database) for the semantic cache key and the calibration directive.

The engine modules are imported from a temporary copy of backend/ with the working
directory inside the copy, like every other block: nothing here can reach
backend/hapm_agile.db. The LLM is replaced by canned answers.
"""
import asyncio
import importlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

from conftest import BACKEND, REPO


@pytest.fixture(scope="module")
def engines():
    root = Path(tempfile.mkdtemp(prefix="hapm_unit_"))
    assert REPO not in root.parents
    for pkg in ("engine", "utils", "database"):
        shutil.copytree(BACKEND / pkg, root / pkg, ignore=shutil.ignore_patterns("__pycache__"))
    cwd = os.getcwd()
    os.chdir(root)
    sys.path.insert(0, str(root))
    try:
        semantic = importlib.import_module("engine.semantic")
        retro = importlib.import_module("engine.retrospective")
        yield semantic, retro
    finally:
        for name in [m for m in sys.modules if m.split(".")[0] in ("engine", "utils", "database")]:
            del sys.modules[name]
        sys.path.remove(str(root))
        os.chdir(cwd)
        shutil.rmtree(root, ignore_errors=True)


ITEMS = [{"title": "HU-01 Integração com sistema externo", "description": "Sincronizar dados.",
          "reach": 1000, "strategic_alignment": None},
         {"title": "HU-02 Relatório", "description": "Exportar PDF.", "reach": None, "strategic_alignment": 7}]


# ─── Semantic cache key ───────────────────────────────────────────────────────

def test_cache_key_follows_injected_context(engines, monkeypatch):
    semantic, _ = engines
    contexts = iter(["PLANO", "PLANO", "PLANO\n\n[APRENDIZADOS]: [Sprint 1]: diretriz"])
    monkeypatch.setattr(semantic, "get_strategic_context", lambda: next(contexts))
    first, same, after_retro = (semantic.prepare_run(ITEMS) for _ in range(3))
    assert first.fingerprint == same.fingerprint                  # same sheet, same context → cache
    assert first.fingerprint != after_retro.fingerprint           # new directive → new key
    item = ITEMS[0]
    assert semantic._cache_key(item, first) == semantic._cache_key(item, same)
    assert semantic._cache_key(item, first) != semantic._cache_key(item, after_retro)


def test_cache_key_follows_batch_composition_and_missing_metrics(engines, monkeypatch):
    semantic, _ = engines
    monkeypatch.setattr(semantic, "get_strategic_context", lambda: "PLANO")
    full, alone = semantic.prepare_run(ITEMS), semantic.prepare_run(ITEMS[:1])
    assert full.fingerprint != alone.fingerprint                  # comparative score depends on peers
    filled = dict(ITEMS[0], strategic_alignment=8)
    assert semantic._cache_key(ITEMS[0], full) != semantic._cache_key(filled, full)
    assert full.fingerprint == semantic.prepare_run(list(reversed(ITEMS))).fingerprint


def test_batch_serves_cache_without_llm_and_invalidate_forces_reanalysis(engines, monkeypatch):
    semantic, _ = engines
    monkeypatch.setattr(semantic, "get_strategic_context", lambda: "PLANO")
    calls = []

    async def fake_chunk(chunk, run):
        calls.append(len(chunk))
        for it in chunk:
            semantic._RESPONSE_CACHE[semantic._cache_key(it, run)] = {"innovation_score": 6}
        return len(chunk)

    monkeypatch.setattr(semantic, "_evaluate_chunk", fake_chunk)
    semantic._RESPONSE_CACHE.clear()
    run = semantic.prepare_run(ITEMS)
    assert asyncio.run(semantic.evaluate_semantics_batch(ITEMS, run)) == 2 and calls == [2]
    assert asyncio.run(semantic.evaluate_semantics_batch(ITEMS, semantic.prepare_run(ITEMS))) == 2
    assert calls == [2]                                           # second call: cache, no LLM
    assert semantic.invalidate_items(ITEMS) == 2
    asyncio.run(semantic.evaluate_semantics_batch(ITEMS, semantic.prepare_run(ITEMS)))
    assert calls == [2, 2]


# ─── Calibration directive ────────────────────────────────────────────────────

OVERRUN = [{"title": "HU-06 Integração com Censo", "estimated": 5, "actual": 8, "feedback": "API instável"},
           {"title": "HU-01 Formulário", "estimated": 3, "actual": 3, "feedback": "ok"},
           {"title": "HU-04 Exportação", "estimated": 2, "actual": 2, "feedback": "ok"}]
UNDERRUN = [dict(s, actual=s["estimated"] - 1) for s in OVERRUN]


def test_direction_is_computed_in_code(engines):
    _, retro = engines
    over = retro._compute_deltas(OVERRUN)["summary"]
    assert (over["direction"], over["over"], over["under"], over["total"]) == ("subestima", 1, 0, 3)
    assert "ACIMA" in over["sentence"] and "SUBESTIMA" in over["sentence"]
    under = retro._compute_deltas(UNDERRUN)["summary"]
    assert under["direction"] == "superestima" and "SUPERESTIMA" in under["sentence"]
    balanced = retro._compute_deltas(OVERRUN[:1] + UNDERRUN[1:2])["summary"]
    assert balanced["direction"] == "equilibrada"


@pytest.mark.parametrize("text, reason", [
    ("A equipe superestima tarefas de integração em aproximadamente +60%.", "direction"),
    ("A equipe subestima integrações em +60%. Ajuste o risk_adjustment_score.", "internal"),
    ("A equipe subestima integrações em +60%, calculado a partir dos deltas reais.", "template"),
    ("A equipe subestima integrações em +60%. Ajuste o risco técnico para 1,5.", "fractional"),
    ("A equipe subestima [padrão identificado nos dados].", "template"),
])
def test_validator_rejects_known_failures(engines, text, reason):
    _, retro = engines
    problems = retro._directive_problems(text, retro._compute_deltas(OVERRUN)["summary"])
    assert any(reason in p for p in problems), problems


def test_validator_accepts_good_and_deterministic_text(engines):
    _, retro = engines
    analysis = retro._compute_deltas(OVERRUN)
    good = ("A equipe subestima o esforço de integrações com sistemas externos em cerca de 60%, "
            "como em 'HU-06 Integração com Censo'. Trate histórias semelhantes como de maior risco técnico.")
    assert retro._directive_problems(good, analysis["summary"]) == []
    for data in (OVERRUN, UNDERRUN, OVERRUN[:1] + UNDERRUN[1:2]):
        a = retro._compute_deltas(data)
        assert retro._directive_problems(retro._deterministic_directive(a), a["summary"]) == []


def _fake_llm(monkeypatch, retro, directives):
    answers = iter(directives)

    async def fake_generate(prompt, **kw):
        import json
        return json.dumps({"retro_questions": ["a", "b", "c"], "process_improvements": "x",
                           "ai_learnings_for_next_sprint": next(answers)})
    monkeypatch.setattr(retro, "generate_json", fake_generate)


@pytest.mark.parametrize("answers, source", [
    (["A equipe subestima integrações em cerca de 60%, como em 'HU-06'. Trate-as como mais arriscadas."], "ai"),
    (["A equipe superestima integrações.",
      "A equipe subestima integrações em cerca de 60%, como em 'HU-06'. Trate-as como mais arriscadas."], "ai_retry"),
    (["A equipe superestima integrações.", "Ajuste o risk_adjustment_score para 1,5."], "deterministic"),
])
def test_retro_regenerates_once_then_falls_back(engines, monkeypatch, answers, source):
    _, retro = engines
    _fake_llm(monkeypatch, retro, answers)
    result = asyncio.run(retro.analyze_sprint_retro(OVERRUN))
    assert result["directive_source"] == source
    assert retro._directive_problems(result["ai_learnings_for_next_sprint"], result["deviation_summary"]) == []


def test_retro_prompt_has_no_concrete_example_values(engines):
    """Rule 8 of CLAUDE.md: the only numbers in the prompt come from the sprint data
    (and the fixed thresholds of the analysis guidelines)."""
    import re
    _, retro = engines
    analysis = retro._compute_deltas([{"title": "História", "estimated": 0, "actual": 0}])
    prompt = retro._build_prompt(analysis)
    numbers = set(re.findall(r"\d+", prompt))
    assert numbers <= {"0", "50", "30", "1", "2", "3", "4", "10"}, numbers
