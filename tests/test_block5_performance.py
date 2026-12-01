"""BLOCK 5 — performance figures for planning the defense.

Backend startup, full prioritization and retrospective times are recorded by the other
blocks (see the "HAPM — measurements" section of the pytest summary). This module adds
the Ollama cold vs. warm call: the model is unloaded (keep_alive=0) and called twice.
"""
import httpx
import pytest

from conftest import OLLAMA_MODEL, OLLAMA_URL, ollama_generate

pytestmark = [pytest.mark.llm, pytest.mark.usefixtures("ollama_cpu")]


def test_5_ollama_cold_and_warm_call(metrics):
    httpx.post(f"{OLLAMA_URL}/api/generate", json={"model": OLLAMA_MODEL, "keep_alive": 0}, timeout=60)
    loaded = httpx.get(f"{OLLAMA_URL}/api/ps", timeout=10).json().get("models", [])
    assert not loaded, f"model still loaded: {loaded}"
    cold = ollama_generate(keep_alive="30m")
    warm = ollama_generate(keep_alive="30m")
    vram = [m.get("size_vram", 0) for m in httpx.get(f"{OLLAMA_URL}/api/ps", timeout=10).json()["models"]]
    metrics["ollama_cold_call_seconds"] = cold
    metrics["ollama_warm_call_seconds"] = warm
    metrics["ollama_size_vram_after_load"] = vram
    assert all(v == 0 for v in vram), "model loaded on GPU"
    assert warm < cold
