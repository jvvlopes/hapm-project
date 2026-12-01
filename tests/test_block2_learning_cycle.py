"""BLOCK 2 — full cycle with the LLM on a NEW, empty database.

Upload Cenário 1 → hypothesis criteria → sprint → estimates → retrospective →
directive re-injected in the next prioritization → dashboard.
Tests run in file order and share state; a failed step skips the ones that depend on it.
"""
import re

import openpyxl
import pytest

from conftest import CENARIOS, FALLBACK_MARKERS, client_for, collect_sse, last_of

pytestmark = [pytest.mark.llm, pytest.mark.usefixtures("ollama_cpu")]

XLSX = CENARIOS / "hapm_cenario1_diagnostico.xlsx"
CONTEXT = CENARIOS / "contexto_cenario1_diagnostico.txt"
FIBONACCI = {1, 2, 3, 5, 8, 13, 21}
BOUNDS = {"reach": (100, 10000), "impact": (1, 10), "confidence": (0, 100),
          "effort_story_points": (1, 21), "job_size": (1, 21), "business_value": (1, 10),
          "time_criticality": (1, 10), "risk_reduction": (1, 10), "strategic_alignment": (1, 10)}
# Fragments of the abstract template in engine/retrospective.py that must never be copied
TEMPLATE_FRAGMENTS = ("[", "]", "subestima/superestima", "padrão identificado",
                      "calculado a partir", "calculado com base", "ação de calibragem")
# Internal field names / jargon that must never reach the text read by the team
INTERNAL_NAMES = ("delta", "risk_adjustment", "_score", "estimated_sp", "actual_sp", "overrun", "underrun")
SNAKE_CASE = re.compile(r"\b[a-z]+_[a-z0-9_]+\b", re.IGNORECASE)
FRACTION = re.compile(r"\d+[.,]\d+(?!\s*%)")
PT_WORDS = (" a ", " o ", " de ", " que ", " para ", " em ", " com ", "equipe", "ção", "ões", " não ")

STATE: dict = {}


def need(*keys):
    missing = [k for k in keys if k not in STATE]
    if missing:
        pytest.skip(f"depends on an earlier step that did not complete: {missing}")


@pytest.fixture(scope="module")
def server(make_server):
    srv = make_server(None, None, label="block2")   # no database file: init_db() creates an empty one
    yield srv
    srv.stop()   # free the port for the next block


@pytest.fixture(scope="module")
def api(server):
    with client_for(server) as c:
        yield c


def sheet_rows():
    ws = openpyxl.load_workbook(XLSX).active
    rows = list(ws.iter_rows(values_only=True))
    header = list(rows[0])
    return [dict(zip(header, r)) for r in rows[1:] if any(v is not None for v in r)]


def upload(api):
    with open(XLSX, "rb") as f:
        files = {"file": (XLSX.name, f.read(),
                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    return collect_sse(api, "POST", "/upload-and-prioritize", files=files)


def test_2_1_upload_and_prioritize(api, metrics):
    r = api.put("/strategic-context", json={"content": CONTEXT.read_text(encoding="utf-8")})
    assert r.status_code == 200
    events, seconds = upload(api)
    complete = last_of(events, "complete")
    start = last_of(events, "start")
    metrics["prioritization_8_items_seconds"] = seconds
    metrics["prioritization_eta_seconds"] = f"{start['eta_seconds']} ({start['eta_basis']})"
    assert complete["prioritization_id"]
    assert len(complete["result"]["backlog"]) == 8
    STATE["prio_id"] = complete["prioritization_id"]
    STATE["backlog"] = complete["result"]["backlog"]
    STATE["weights"] = complete["result"]["weight_configuration"]


def test_2_2_hypothesis_criteria(server, metrics):
    need("backlog")
    backlog = STATE["backlog"]
    S = [it["semantic_score_normalized"] for it in backlog]
    E = [float(it["strategic_alignment"]) for it in backlog]
    metrics["block2_S_values"] = sorted(S)
    metrics["block2_E_values"] = sorted(E)

    problems = []
    if len(set(S)) < 4 or max(S) - min(S) < 3:
        problems.append(f"S does not discriminate: {sorted(S)} (need >=4 distinct, range >=3)")
    if len(set(E)) < 2:
        problems.append(f"E is constant: {sorted(E)}")
    for it in backlog:
        triple = (it["innovation_score"], it["risk_adjustment_score"], it["semantic_value_score"])
        if triple == (5, 5, 5) or any(m in (it.get("ai_justification") or "") for m in FALLBACK_MARKERS):
            problems.append(f"fallback on '{it['title']}': {triple} {it.get('ai_justification')!r}")

    by_final = [it["title"] for it in sorted(backlog, key=lambda x: -x["final_priority_score"])]
    by_q = [it["title"] for it in sorted(backlog, key=lambda x: -x["quantitative_score_normalized"])]
    metrics["block2_order_differs_from_Q"] = by_final != by_q
    if by_final == by_q:
        problems.append("final order equals the Q-only order: fusion changed nothing")

    # Data Imputation: every cell left blank in the sheet must come back filled, in range
    items = {it["title"]: it for it in backlog}
    imputed = 0
    for row in sheet_rows():
        it = items[row["title"]]
        for key, (lo, hi) in BOUNDS.items():
            if row.get(key) is None:
                value = it.get(key)
                imputed += 1
                if value is None or not (lo <= float(value) <= hi) or float(value) != int(float(value)):
                    problems.append(f"imputation {it['title']}.{key}={value!r} outside {lo}-{hi}")
    for it in backlog:
        for key in ("effort_story_points", "job_size"):
            if int(float(it[key])) not in FIBONACCI:
                problems.append(f"{it['title']}.{key}={it[key]} is not Fibonacci")
    conservative = len(re.findall(r"Imputação ausente para", server.log_text()))
    metrics["block2_imputed_cells"] = imputed
    metrics["block2_conservative_defaults_used"] = conservative
    if conservative:
        problems.append(f"{conservative} blank cell(s) got the conservative default instead of an AI value")
    assert not problems, "\n".join(problems)


def test_2_3_draft_sprint_creation_and_guards(api):
    need("prio_id", "backlog")
    listing = {p["id"]: p for p in api.get("/prioritizations").json()}
    assert listing[STATE["prio_id"]]["status"] == "draft"

    assert api.post("/sprints/create", json={"backlog": []}).status_code == 400

    subset = sorted(STATE["backlog"], key=lambda x: x["priority_rank"])[:5]
    r = api.post("/sprints/create", json={"sprint_name": "Sprint teste", "backlog": subset,
                                          "weight_configuration": STATE["weights"],
                                          "prioritization_id": STATE["prio_id"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["feature_map"]) == 5
    STATE["sprint_id"], STATE["feature_map"], STATE["subset"] = body["sprint_id"], body["feature_map"], subset

    second = api.post("/sprints/create", json={"backlog": subset[:1]})
    assert second.status_code == 409, second.text

    listing = {p["id"]: p for p in api.get("/prioritizations").json()}
    assert listing[STATE["prio_id"]]["status"] == "promoted"
    assert listing[STATE["prio_id"]]["sprint_id"] == STATE["sprint_id"]


def test_2_4_estimates_and_retrospective(api, metrics):
    need("sprint_id", "feature_map", "subset")
    sp = {it["title"]: float(it["effort_story_points"]) for it in STATE["subset"]}
    fm = STATE["feature_map"]
    estimates = [{"feature_id": f["db_id"], "estimated_hours_team": sp[f["title"]] * 4} for f in fm]
    r = api.put(f"/sprints/{STATE['sprint_id']}/estimates", json={"estimates": estimates})
    assert r.status_code == 200 and r.json()["updated"] == len(fm), r.text

    # Fictitious execution: integrations overrun, the rest exactly on plan → the team UNDERESTIMATES
    feedback = []
    for i, f in enumerate(fm):
        est = sp[f["title"]]
        overrun = "Integra" in f["title"] or i == 0
        feedback.append({"feature_id": f["db_id"],
                         "actual_effort": est * (1.6 if overrun else 1.0),
                         "actual_hours": est * 4 * (1.5 if overrun else 0.9),
                         "team_feedback": "Dependência externa atrasou a entrega." if overrun else "Sem impedimentos."})
    events, seconds = collect_sse(api, "POST", f"/sprints/{STATE['sprint_id']}/retrospective",
                                  json={"feedback": feedback})
    metrics["retrospective_seconds"] = seconds
    result = last_of(events, "complete")["result"]
    directive = (result.get("ai_learnings_for_next_sprint") or "").strip()
    metrics["block2_directive"] = directive
    metrics["block2_directive_source"] = result.get("directive_source")
    assert directive, f"empty directive (fallback?): {result}"
    assert "indisponível" not in (result.get("process_improvements") or "")
    sprint = next(s for s in api.get("/sprints").json() if s["id"] == STATE["sprint_id"])
    assert sprint["status"] == "closed" and sprint["ai_learnings"] == directive
    # The next steps depend on a closed sprint with a directive, not on its wording
    STATE["directive"] = directive

    low = f" {directive.lower()} "
    problems = []
    if sum(w in low for w in PT_WORDS) < 3:
        problems.append("does not look like Portuguese")
    # Real effort above the estimate (overrun) means the team UNDERESTIMATES
    if "subestim" not in low or "superestim" in low:
        problems.append("direction: overrun must read 'subestima' and never 'superestima'")
    internal = sorted({n for n in INTERNAL_NAMES if n in low} | set(SNAKE_CASE.findall(directive)))
    if internal:
        problems.append(f"internal field names: {internal}")
    copied = [frag for frag in TEMPLATE_FRAGMENTS if frag in low]
    if copied:
        problems.append(f"copies the prompt template: {copied}")
    if FRACTION.findall(directive):
        problems.append(f"fractional values: {FRACTION.findall(directive)}")
    assert not problems, f"{problems}: {directive!r}"


def test_2_5a_context_injector_includes_directive(api):
    need("directive")
    ctx = api.get("/debug/context").json()
    assert ctx["has_previous_learnings"] is True
    assert STATE["directive"] in ctx["full_context"]


def test_2_5b_second_upload_reanalyses_with_directive(api, server, metrics):
    """The directive must reach the semantic prompt of the NEXT prioritization."""
    need("directive")
    offset = server.log_size()
    events, seconds = upload(api)
    metrics["second_upload_seconds"] = seconds
    last_of(events, "complete")
    log = server.log_since(offset)
    cache_hit = "Todas as histórias já estavam em cache" in log
    injected = "Lições de 1 sprint(s) injetadas no contexto da IA." in log
    metrics["second_upload_semantic_cache_hit"] = cache_hit
    assert injected and not cache_hit, (
        f"second upload took {seconds}s; semantic cache hit={cache_hit}, directive injected={injected}. "
        "The same stories were served from the in-memory semantic cache, so the prompt "
        "with the new directive was never sent to the LLM.")
    STATE["second_backlog"] = last_of(events, "complete")["result"]["backlog"]


def test_2_5c_same_sheet_same_context_is_served_from_cache(api, server, metrics):
    """The cache stays: re-sending the sheet without any context change must not call the LLM."""
    need("second_backlog")
    offset = server.log_size()
    events, seconds = upload(api)
    metrics["third_upload_same_context_seconds"] = seconds
    backlog = last_of(events, "complete")["result"]["backlog"]
    log = server.log_since(offset)
    assert "Todas as histórias já estavam em cache" in log and "Ollama call" not in log, log[-1500:]
    assert seconds < 10
    scores = lambda b: {it["title"]: it["semantic_score_normalized"] for it in b}
    assert scores(backlog) == scores(STATE["second_backlog"])


def test_2_6_dashboard_shows_closed_sprint(api):
    need("directive")
    d = api.get("/dashboard").json()
    assert [s["id"] for s in d["sprints"]] == [STATE["sprint_id"]]
    s = d["sprints"][0]
    assert s["planned_sp"] > 0 and s["actual_sp"] > 0
    assert s["team_mape"] is not None and s["ai_learnings"] == STATE["directive"]
    assert d["average_velocity"] == pytest.approx(s["planned_sp"])
