"""BLOCK 3.1 — AI hour suggestions on a copy of the demo database (uses the LLM)."""
import pytest

from conftest import DEMO_DATA, DEMO_DB, client_for, collect_sse, last_of

pytestmark = [pytest.mark.llm, pytest.mark.usefixtures("ollama_cpu")]


@pytest.fixture(scope="module")
def server(make_server):
    srv = make_server(DEMO_DB, DEMO_DATA, label="block3")
    yield srv
    srv.stop()   # free the port for the next block


@pytest.fixture(scope="module")
def api(server):
    with client_for(server) as c:
        yield c


def test_3_1_suggestions_use_closed_sprint_history(api, server, metrics):
    listing = api.get("/prioritizations").json()
    prio = next(p for p in listing if p["name"] == "hapm_cenario1_sprint4")
    backlog = api.get(f"/prioritizations/{prio['id']}").json()["result"]["backlog"]

    # Expected history = every feature of a closed sprint with real hours
    history_titles, history_count = set(), 0
    for s in api.get("/sprints").json():
        if s["status"] == "closed":
            for f in api.get(f"/sprints/{s['id']}/features").json()["features"]:
                if f["actual_hours"] is not None:
                    history_titles.add(f["title"])
                    history_count += 1

    r = api.post("/sprints/create", json={"sprint_name": "Sprint ensaio estimativa", "backlog": backlog})
    assert r.status_code == 200, r.text
    sprint_id = r.json()["sprint_id"]

    offset = server.log_size()
    events, seconds = collect_sse(api, "POST", f"/sprints/{sprint_id}/suggest-estimates")
    start = last_of(events, "start")
    complete = last_of(events, "complete")
    suggestions = [e for e in events if e["type"] == "suggestion"]
    metrics["suggest_estimates_8_items_seconds"] = seconds
    metrics["suggest_estimates_values"] = [s["suggested_hours"] for s in suggestions]

    assert start["history_count"] == history_count == 48
    assert len(suggestions) == 8 and complete["suggested"] == 8, [s["justification"] for s in suggestions]
    for s in suggestions:
        assert isinstance(s["suggested_hours"], (int, float)) and s["suggested_hours"] > 0, s
        unknown = [t for t in s["similar_items"] if t not in history_titles]
        assert not unknown, f"similar items not in the history: {unknown}"
    assert any(s["similar_items"] for s in suggestions), "no suggestion cited a similar past story"
    assert server.log_since(offset).count("Ollama call") >= 8

    feats = api.get(f"/sprints/{sprint_id}/features").json()["features"]
    assert all(f["suggested_hours_ai"] and f["suggested_hours_ai"] > 0 for f in feats)
