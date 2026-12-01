"""BLOCK 1 — demo database (no LLM). Server runs on a copy of demo/hapm_demo.db + demo/data."""
import io

import openpyxl
import pytest

from conftest import DEMO_DATA, DEMO_DB, FALLBACK_MARKERS, client_for

DEMO_PRIO = "hapm_cenario1_sprint4"          # Cenário 1, 2nd round (shown in the defense)
SECOND_ROUND = ("hapm_cenario1_sprint4", "hapm_cenario2_sprint5", "hapm_cenario3_sprint6")
TEMPLATE_KEYS = ["title", "description", "reach", "impact", "confidence", "effort_story_points",
                 "business_value", "time_criticality", "risk_reduction", "job_size",
                 "strategic_alignment"]


@pytest.fixture(scope="module")
def server(make_server):
    srv = make_server(DEMO_DB, DEMO_DATA, label="block1")
    yield srv
    srv.stop()   # free the port for the next block


@pytest.fixture(scope="module")
def api(server):
    with client_for(server) as c:
        yield c


@pytest.fixture(scope="module")
def prios(api):
    listing = api.get("/prioritizations").json()
    return {p["name"]: api.get(f"/prioritizations/{p['id']}").json() for p in listing}


def test_1_1_backend_up_and_ollama_online(server, api, metrics):
    metrics["block1_backend_startup_seconds"] = server.startup_seconds
    assert api.get("/docs").status_code == 200
    health = api.get("/health/ollama").json()
    assert health["status"] == "online", health
    assert health["model_available"] is True, health


def test_1_2_prioritizations_and_scenario1_ranking(api, prios):
    listing = api.get("/prioritizations").json()
    assert len(listing) == 6
    assert {p["status"] for p in listing} == {"promoted"}

    backlog = prios[DEMO_PRIO]["result"]["backlog"]
    assert len(backlog) == 8
    for item in backlog:
        for key in ("quantitative_score_normalized", "semantic_score_normalized", "strategic_alignment",
                    "final_priority_score", "fusion_breakdown"):
            assert item.get(key) is not None, (item["title"], key)
        assert (item.get("ai_justification") or "").strip(), item["title"]

    by_rank = {i["priority_rank"]: i for i in backlog}
    scores = [by_rank[r]["final_priority_score"] for r in sorted(by_rank)]
    assert scores == sorted(scores, reverse=True)

    first, second, fourth = by_rank[1], by_rank[2], by_rank[4]
    assert "Preenchimento guiado" in first["title"] and first["final_priority_score"] == pytest.approx(7.63, abs=0.005)
    assert "Censo Escolar" in second["title"]
    assert second["final_priority_score"] == pytest.approx(6.84, abs=0.005)
    assert second["quantitative_score_normalized"] == pytest.approx(3.42, abs=0.005)
    assert second["semantic_score_normalized"] == pytest.approx(8.67, abs=0.005)
    assert float(second["strategic_alignment"]) == pytest.approx(10)
    assert "PDF/Excel" in fourth["title"]
    assert fourth["quantitative_score_normalized"] == pytest.approx(9.24, abs=0.005)


def test_1_3_fusion_formula_holds_for_every_item(prios):
    checked = 0
    for name, detail in prios.items():
        result = detail["result"]
        w = result["weight_configuration"]
        for it in result["backlog"]:
            expected = (w["quantitative_weight"] * it["quantitative_score_normalized"]
                        + w["semantic_weight"] * it["semantic_score_normalized"]
                        + w["strategic_weight"] * float(it["strategic_alignment"]))
            assert it["final_priority_score"] == pytest.approx(expected, abs=0.01), (name, it["title"])
            checked += 1
    assert checked == 49   # 8 + 8 + 9 (one copy from the global backlog) + 8 + 8 + 8


def test_1_4_second_round_has_no_fallback(prios):
    for name in SECOND_ROUND:
        for it in prios[name]["result"]["backlog"]:
            just = it.get("ai_justification") or ""
            assert not any(m in just for m in FALLBACK_MARKERS), (name, it["title"], just)
            triple = (it["innovation_score"], it["risk_adjustment_score"], it["semantic_value_score"])
            assert triple != (5, 5, 5), (name, it["title"])


def test_1_5_sprints_closed_with_learnings_and_hours(api, prios):
    sprints = api.get("/sprints").json()
    assert len(sprints) == 6
    assert {s["status"] for s in sprints} == {"closed"}
    assert all((s["ai_learnings"] or "").strip() for s in sprints)

    second_round_sprints = {prios[n]["sprint_id"] for n in SECOND_ROUND}
    assert len(second_round_sprints) == 3
    for sid in second_round_sprints:
        feats = api.get(f"/sprints/{sid}/features").json()["features"]
        assert feats
        for f in feats:
            for key in ("estimated_hours_team", "suggested_hours_ai", "actual_hours"):
                assert f[key] is not None, (sid, f["title"], key)


def test_1_6_dashboard_matches_verified_numbers(api):
    d = api.get("/dashboard").json()
    assert len(d["sprints"]) == 6
    assert d["average_velocity"] == pytest.approx(29.7)
    acc = d["accuracy_summary"]
    assert acc["team_mape"] == pytest.approx(10.9) and acc["team_n"] == 48
    assert acc["ai_mape"] == pytest.approx(25.9) and acc["ai_n"] == 24


def test_1_7_weights_and_strategic_context(api):
    w = api.get("/weights").json()
    assert sum(w.values()) == pytest.approx(1.0)
    assert w == {"quantitative_weight": 0.4, "semantic_weight": 0.4, "strategic_weight": 0.2}
    assert api.get("/strategic-context").json()["content"].strip()


def test_1_8_template_downloads_and_opens(api):
    r = api.get("/template")
    assert r.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    header = [c.value for c in ws[1]]
    assert header == TEMPLATE_KEYS
    assert ws.cell(row=2, column=1).value   # data starts on row 2, no legend rows
