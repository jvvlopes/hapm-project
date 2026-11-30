#!/usr/bin/env bash
# Shared helpers for the macOS scripts.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
VENV="$BACKEND/.venv"
OLLAMA_URL="${OLLAMA_BASE_URL:-http://localhost:11434}"
MODEL="${OLLAMA_MODEL:-llama3}"
BACKEND_PORT=8000
FRONTEND_PORT=5173

bold()  { printf "\n\033[1m%s\033[0m\n" "$1"; }
ok()    { printf "  \033[32m✓\033[0m %s\n" "$1"; }
warn()  { printf "  \033[33m!\033[0m %s\n" "$1"; }
fail()  { printf "\n\033[31mERRO:\033[0m %s\n\n" "$1"; exit 1; }

port_busy() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

ollama_up() { curl -sf "$OLLAMA_URL/api/tags" >/dev/null 2>&1; }

ensure_ollama() {
  if ollama_up; then ok "Ollama respondendo em $OLLAMA_URL"; return; fi
  warn "Ollama não está rodando. Abrindo o aplicativo..."
  open -a Ollama 2>/dev/null || (nohup ollama serve >/dev/null 2>&1 &)
  for _ in $(seq 1 30); do ollama_up && { ok "Ollama iniciado"; return; }; sleep 1; done
  fail "O Ollama não respondeu em 30 s. Abra o aplicativo Ollama manualmente e rode o script de novo."
}

model_present() { ollama list 2>/dev/null | awk 'NR>1{print $1}' | grep -Eq "^${MODEL}(:latest)?$"; }
