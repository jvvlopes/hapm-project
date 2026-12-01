"""Shared infrastructure for the HAPM functional test suite.

Safety rules enforced here (see tests/README.md):
  * backend/hapm_agile.db (TCC data) is never opened by the backend under test:
    every server runs from a temporary COPY of backend/ outside the repository,
    with its own database file. The md5 of the real database and of the demo
    database is checked at the start and at the end of the session.
  * The code of the software is never modified; tests only talk HTTP.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
FRONTEND = REPO / "frontend"
DEMO = REPO / "demo"
DEMO_DB = DEMO / "hapm_demo.db"
DEMO_DATA = DEMO / "data"
CENARIOS = DEMO / "cenarios"
REAL_DB = BACKEND / "hapm_agile.db"

OLLAMA_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3")
TEST_PORT = int(os.environ.get("HAPM_TEST_PORT", "8010"))
METRICS_FILE = Path(os.environ.get("HAPM_METRICS_FILE",
                                   Path(tempfile.gettempdir()) / "hapm_test_metrics.json"))

PROTECTED = {"backend/hapm_agile.db": REAL_DB, "demo/hapm_demo.db": DEMO_DB}

# Text the semantic engine writes when it falls back to default values
FALLBACK_MARKERS = ("Ollama indisponível", "Valores padrão")


# ─── Markers, md5 guard and metrics ───────────────────────────────────────────

def pytest_configure(config):
    config.addinivalue_line("markers", "llm: test calls the local LLM (Ollama/llama3); slow on CPU")


def _md5(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_MD5_START: dict[str, str | None] = {}
_MD5_END: dict[str, str | None] = {}
METRICS: dict[str, object] = {}


def pytest_sessionstart(session):
    for name, path in PROTECTED.items():
        _MD5_START[name] = _md5(path)


def pytest_sessionfinish(session, exitstatus):
    changed = False
    for name, path in PROTECTED.items():
        _MD5_END[name] = _md5(path)
        changed |= _MD5_START.get(name) != _MD5_END[name]
    if METRICS:
        previous = {}
        if METRICS_FILE.exists():
            try:
                previous = json.loads(METRICS_FILE.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                previous = {}
        previous.update(METRICS)
        METRICS_FILE.write_text(json.dumps(previous, indent=2, ensure_ascii=False), encoding="utf-8")
    if changed:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter):
    tr = terminalreporter
    tr.section("HAPM — protected databases (md5)")
    for name in PROTECTED:
        start, end = _MD5_START.get(name), _MD5_END.get(name)
        status = "UNCHANGED" if start == end else "CHANGED!"
        tr.write_line(f"{name:24} start={start}  end={end}  {status}")
    if METRICS:
        tr.section("HAPM — measurements")
        for key, value in METRICS.items():
            tr.write_line(f"{key}: {value}")
        tr.write_line(f"(saved to {METRICS_FILE})")


@pytest.fixture(scope="session")
def metrics():
    return METRICS


# ─── Temporary backend copy + uvicorn ─────────────────────────────────────────

def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


class BackendServer:
    """A throwaway copy of backend/ served by uvicorn from inside the copy.

    The SQLite URL is relative (sqlite:///./hapm_agile.db), so the working
    directory of uvicorn decides which database is used: always the copy's.
    """

    def __init__(self, db_source: Path | None, data_source: Path | None,
                 port: int = TEST_PORT, env: dict | None = None, label: str = "backend"):
        self.port = port
        self.base_url = f"http://127.0.0.1:{port}"
        self.root = Path(tempfile.mkdtemp(prefix=f"hapm_{label}_"))
        if REPO in self.root.parents or self.root == REPO:
            raise RuntimeError("temporary copy must live outside the repository")
        self.backend = self.root / "backend"
        shutil.copytree(BACKEND, self.backend, ignore=shutil.ignore_patterns(
            ".venv", "venv", "__pycache__", "*.db", "*.db-journal", "*.sqlite3",
            ".env", "data", "logs", "*.log"))
        (self.backend / "data").mkdir()
        if data_source is not None:
            for f in Path(data_source).iterdir():
                if f.is_file():
                    shutil.copy2(f, self.backend / "data" / f.name)
        self.db_path = self.backend / "hapm_agile.db"
        if db_source is not None:
            shutil.copy2(db_source, self.db_path)
        self.log_path = self.root / "uvicorn.log"
        self.env = env or {}
        self.proc: subprocess.Popen | None = None
        self.startup_seconds: float | None = None

    def start(self, timeout: float = 60.0):
        if _port_in_use(self.port):
            raise RuntimeError(f"port {self.port} is already in use — stop the other server first")
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHONIOENCODING": "utf-8", **self.env}
        self._log = open(self.log_path, "wb")
        t0 = time.monotonic()
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=self.backend, stdout=self._log, stderr=subprocess.STDOUT, env=env)
        deadline = t0 + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"uvicorn exited early:\n{self.log_text()[-3000:]}")
            try:
                if httpx.get(f"{self.base_url}/docs", timeout=1.0).status_code == 200:
                    self.startup_seconds = round(time.monotonic() - t0, 2)
                    return self
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        raise RuntimeError(f"backend did not answer /docs in {timeout}s:\n{self.log_text()[-3000:]}")

    def log_text(self) -> str:
        try:
            return self.log_path.read_bytes().decode("utf-8", errors="replace")
        except OSError:
            return ""

    def log_size(self) -> int:
        try:
            return self.log_path.stat().st_size
        except OSError:
            return 0

    def log_since(self, offset: int) -> str:
        return self.log_path.read_bytes()[offset:].decode("utf-8", errors="replace")

    def stop(self):
        if getattr(self, "_stopped", False):
            return
        self._stopped = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=15)
        if getattr(self, "_log", None):
            self._log.close()
        for _ in range(20):  # Windows may hold the SQLite file for a moment
            try:
                shutil.rmtree(self.root)
                return
            except OSError:
                time.sleep(0.5)
        shutil.rmtree(self.root, ignore_errors=True)


@pytest.fixture(scope="session")
def make_server():
    """Factory: make_server(db_source, data_source, port=..., env=..., label=...)."""
    servers: list[BackendServer] = []

    def _make(db_source, data_source, **kw):
        srv = BackendServer(db_source, data_source, **kw)
        servers.append(srv)            # registered first: the copy is removed even if start() fails
        try:
            srv.start()
        except Exception:
            srv.stop()
            raise
        METRICS.setdefault("backend_startup_seconds", [])
        METRICS["backend_startup_seconds"].append(srv.startup_seconds)
        return srv

    yield _make
    for srv in servers:
        srv.stop()


def client_for(server: BackendServer, read_timeout: float = 1800.0) -> httpx.Client:
    return httpx.Client(base_url=server.base_url,
                        timeout=httpx.Timeout(30.0, read=read_timeout))


# ─── SSE ──────────────────────────────────────────────────────────────────────

def sse_events(client: httpx.Client, method: str, url: str, **kwargs):
    """Consume a Server-Sent Events response as a stream, yielding parsed `data:` payloads."""
    with client.stream(method, url, **kwargs) as response:
        assert response.status_code == 200, (
            f"{method} {url} -> {response.status_code}: {response.read().decode('utf-8', 'replace')[:500]}")
        for line in response.iter_lines():
            if line.startswith("data: "):
                yield json.loads(line[len("data: "):])


def collect_sse(client: httpx.Client, method: str, url: str, **kwargs) -> tuple[list[dict], float]:
    t0 = time.monotonic()
    events = list(sse_events(client, method, url, **kwargs))
    return events, round(time.monotonic() - t0, 1)


def last_of(events: list[dict], kind: str) -> dict:
    matches = [e for e in events if e.get("type") == kind]
    assert matches, f"no '{kind}' event; types seen: {[e.get('type') for e in events]}"
    return matches[-1]


# ─── Ollama ───────────────────────────────────────────────────────────────────

def ollama_generate(prompt: str = "ok", keep_alive=None, num_predict: int = 1, timeout: float = 900.0) -> float:
    body = {"model": OLLAMA_MODEL, "prompt": prompt, "stream": False,
            "options": {"num_predict": num_predict}}
    if keep_alive is not None:
        body["keep_alive"] = keep_alive
    t0 = time.monotonic()
    r = httpx.post(f"{OLLAMA_URL}/api/generate", json=body, timeout=timeout)
    r.raise_for_status()
    return round(time.monotonic() - t0, 2)


@pytest.fixture(scope="session")
def ollama_cpu():
    """Fails fast unless Ollama is up with the model running fully on CPU (size_vram == 0).

    The GTX 1650 (4 GB) cannot hold llama3 8B: partial offload makes the runner die
    silently and the engines fall back to default scores. CPU mode is required.
    """
    try:
        tags = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=10).json()
    except httpx.HTTPError as e:
        pytest.fail(f"Ollama is not answering at {OLLAMA_URL}: {e}")
    names = [m["name"] for m in tags.get("models", [])]
    assert any(n.split(":")[0] == OLLAMA_MODEL for n in names), f"model {OLLAMA_MODEL} not pulled: {names}"
    models = httpx.get(f"{OLLAMA_URL}/api/ps", timeout=10).json().get("models", [])
    if not models:
        ollama_generate()
        models = httpx.get(f"{OLLAMA_URL}/api/ps", timeout=10).json().get("models", [])
    vram = {m["name"]: m.get("size_vram", 0) for m in models}
    if any(v for v in vram.values()):
        pytest.fail("Ollama is using the GPU (size_vram > 0). Restart it in CPU mode: "
                    '$env:CUDA_VISIBLE_DEVICES="-1"; ollama serve   ' + json.dumps(vram))
    return vram
