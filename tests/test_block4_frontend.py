"""BLOCK 4 — frontend build and rehearsal of the defense demo (Playwright, Chromium 1440×900).

The frontend calls the API at a fixed http://localhost:8000 (frontend/src/App.jsx), so the
backend copy of the demo database is served on port 8000 for this block. Video and
screenshots go to HAPM_PLANO_B_DIR (default C:\\Users\\JV\\Desktop\\HAPM_plano_B), outside the
repository: they are the fallback material for the defense.
"""
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
import pytest

from conftest import DEMO_DATA, DEMO_DB, FRONTEND, _port_in_use

NPM = "npm.cmd" if os.name == "nt" else "npm"
FRONT_PORT = 5173
API_PORT = 8000            # fixed in frontend/src/App.jsx
PLANO_B = Path(os.environ.get("HAPM_PLANO_B_DIR", r"C:\Users\JV\Desktop\HAPM_plano_B"))
VIEWPORT = {"width": 1440, "height": 900}


def _run(cmd, timeout=900):
    p = subprocess.run(cmd, cwd=FRONTEND, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    assert p.returncode == 0, f"{' '.join(cmd)} failed ({p.returncode}):\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}"
    return p


def _kill_tree(proc):
    if proc.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        else:
            proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_4_1_npm_ci_and_build(metrics):
    t0 = time.monotonic()
    _run([NPM, "ci", "--no-audit", "--no-fund", "--loglevel=error"])
    out_dir = Path(tempfile.mkdtemp(prefix="hapm_dist_"))   # build output stays out of the repo
    try:
        build = _run([NPM, "run", "build", "--", "--outDir", str(out_dir), "--emptyOutDir"])
        assert (out_dir / "index.html").exists()
        assert "error" not in build.stderr.lower(), build.stderr
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)
    metrics["frontend_ci_build_seconds"] = round(time.monotonic() - t0, 1)


@pytest.fixture(scope="module")
def demo_stack(make_server):
    if _port_in_use(API_PORT):
        pytest.fail("port 8000 is busy: another backend is running there — stop it before the rehearsal")
    if _port_in_use(FRONT_PORT):
        pytest.fail("port 5173 is busy: stop the other Vite dev server before the rehearsal")
    backend = make_server(DEMO_DB, DEMO_DATA, port=API_PORT, label="block4")
    log = open(Path(backend.root) / "vite.log", "wb")
    vite = subprocess.Popen([NPM, "run", "dev", "--", "--port", str(FRONT_PORT), "--strictPort"],
                            cwd=FRONTEND, stdout=log, stderr=subprocess.STDOUT)
    url = f"http://localhost:{FRONT_PORT}"
    try:
        for _ in range(120):
            try:
                if httpx.get(url, timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        else:
            pytest.fail("Vite dev server did not start")
        yield url
    finally:
        _kill_tree(vite)
        log.close()
        backend.stop()


def test_4_3_demo_rehearsal_with_video(demo_stack, metrics):
    from playwright.sync_api import expect, sync_playwright

    PLANO_B.mkdir(parents=True, exist_ok=True)
    video_tmp = PLANO_B / "_video_tmp"
    console_errors, page_errors, notes = [], [], []

    def tab(page, label):
        page.locator("nav.tab-nav button.tab-btn", has_text=label).click()

    def shot(page, name, full=False):
        page.wait_for_timeout(600)   # let transitions (150–250 ms) settle
        page.screenshot(path=str(PLANO_B / f"{name}.png"), full_page=full)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport=VIEWPORT, record_video_dir=str(video_tmp),
                                      record_video_size=VIEWPORT, locale="pt-BR")
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        t0 = time.monotonic()

        # ── Planning: Cenário 1 → ranking → panel of "Integração com o Censo Escolar"
        page.goto(demo_stack)
        expect(page.get_by_text("Priorizações salvas")).to_be_visible(timeout=20000)
        expect(page.locator(".badge-ollama-online")).to_be_visible(timeout=20000)
        shot(page, "01_planning_priorizacoes_salvas")
        page.locator(".pz-item", has_text="hapm_cenario1_sprint4").click()
        rows = page.locator("tr.result-row")
        expect(rows).to_have_count(8, timeout=15000)
        expect(rows.nth(0)).to_contain_text("Preenchimento guiado")
        expect(rows.nth(0)).to_contain_text("7.63")
        expect(rows.nth(1)).to_contain_text("Censo Escolar")
        shot(page, "02_planning_ranking_cenario1")
        rows.filter(has_text="Censo Escolar").click()
        panel = page.locator(".detail-panel")
        expect(panel).to_be_visible()
        expect(panel).to_contain_text("Análise Semântica Completa")
        panel.scroll_into_view_if_needed()
        shot(page, "03_planning_painel_censo_escolar")

        # ── Sprints: closed sprint and its calibration directive
        tab(page, "Sprints")
        expect(page.get_by_text("Todas as Sprints")).to_be_visible(timeout=15000)
        sprint_row = page.locator("tr", has_text="Sprint 4 (cenário 1)")
        expect(sprint_row).to_contain_text("closed")
        directive = sprint_row.locator(".td-truncate")
        full_text = directive.get_attribute("title") or ""
        assert len(full_text) > 40, f"directive not rendered: {full_text!r}"
        clipped = directive.evaluate("el => el.scrollWidth > el.clientWidth")
        if clipped:
            notes.append("Sprints tab: the directive is truncated in the table (full text only on hover; "
                         "there is no closed-sprint detail view). Full text is shown in Histórico and Dashboard.")
        sprint_row.scroll_into_view_if_needed()
        directive.hover()
        shot(page, "04_sprints_diretriz_calibragem")

        # ── Dashboard: velocity and team × AI error card
        tab(page, "Dashboard")
        expect(page.get_by_text("Velocity por Sprint")).to_be_visible(timeout=15000)
        expect(page.get_by_text("velocity média: 29,7 SP")).to_be_visible()
        acc = page.locator(".acc-summary")
        expect(acc).to_contain_text("10,9%")
        expect(acc).to_contain_text("25,9%")
        expect(acc).to_contain_text("A equipe errou menos no acumulado")
        shot(page, "05_dashboard")
        shot(page, "05b_dashboard_pagina_inteira", full=True)

        # ── Histórico and Metodologia
        tab(page, "Histórico")
        expect(page.get_by_text("Histórico & Memória")).to_be_visible(timeout=15000)
        expect(page.locator(".tl-learning").first).to_be_visible()
        shot(page, "06_historico")
        tab(page, "Metodologia")
        expect(page.get_by_text("Como o HAPM funciona?")).to_be_visible(timeout=15000)
        shot(page, "07_metodologia")

        metrics["demo_rehearsal_seconds"] = round(time.monotonic() - t0, 1)
        video = page.video
        context.close()
        browser.close()
        final_video = PLANO_B / "roteiro_demo.webm"
        if final_video.exists():
            final_video.unlink()
        Path(video.path()).replace(final_video)
        shutil.rmtree(video_tmp, ignore_errors=True)

    metrics["demo_notes"] = notes
    metrics["plano_b_dir"] = str(PLANO_B)
    assert not page_errors, f"uncaught page errors: {page_errors}"
    assert not console_errors, f"console errors: {console_errors}"
