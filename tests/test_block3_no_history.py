"""BLOCK 3.2 — without history the suggestion endpoint answers without calling Ollama.

The server is started with OLLAMA_BASE_URL pointing to a closed port: if the endpoint
tried to reach the LLM it would fail or hang on retries instead of answering at once.
"""
import time

from conftest import client_for, collect_sse, last_of

ITEMS = [{"title": "HU-A Cadastro de escolas", "description": "Formulário simples.",
          "effort_story_points": 3, "priority_rank": 1},
         {"title": "HU-B Relatório anual", "description": "Exportação em PDF.",
          "effort_story_points": 5, "priority_rank": 2}]


def test_3_2_no_history_does_not_call_ollama(make_server):
    server = make_server(None, None, label="block3b", env={"OLLAMA_BASE_URL": "http://127.0.0.1:9"})
    try:
        with client_for(server) as api:
            sprint_id = api.post("/sprints/create", json={"backlog": ITEMS}).json()["sprint_id"]
            offset = server.log_size()
            t0 = time.monotonic()
            events, _ = collect_sse(api, "POST", f"/sprints/{sprint_id}/suggest-estimates")
            elapsed = time.monotonic() - t0
        log = server.log_since(offset)
    finally:
        server.stop()

    start = last_of(events, "start")
    complete = last_of(events, "complete")
    suggestions = [e for e in events if e["type"] == "suggestion"]
    assert start["history_count"] == 0
    assert len(suggestions) == 2
    assert all(s["no_history"] and s["suggested_hours"] is None for s in suggestions)
    assert complete["suggested"] == 0
    assert "Ollama call" not in log
    assert elapsed < 5, f"took {elapsed:.1f}s"
