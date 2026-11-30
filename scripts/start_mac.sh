#!/usr/bin/env bash
# Starts Ollama (if needed), the backend and the frontend, then opens the browser.
set -euo pipefail
source "$(dirname "$0")/_common.sh"
cd "$ROOT"

[ -x "$VENV/bin/python" ] || fail "Backend não instalado. Rode antes: bash scripts/setup_mac.sh"
[ -d "$FRONTEND/node_modules" ] || fail "Frontend não instalado. Rode antes: bash scripts/setup_mac.sh"

bold "Verificando portas e Ollama"
port_busy "$BACKEND_PORT"  && fail "A porta $BACKEND_PORT já está em uso. Feche o outro programa (ou um HAPM aberto em outro Terminal)."
port_busy "$FRONTEND_PORT" && fail "A porta $FRONTEND_PORT já está em uso. Feche o outro programa (ou um HAPM aberto em outro Terminal)."
ensure_ollama
model_present || fail "Modelo $MODEL não encontrado. Rode: ollama pull $MODEL"

# Load the model into memory now and keep it there, so the first request during a demo is fast.
curl -sf "$OLLAMA_URL/api/generate" \
  -d "{\"model\":\"$MODEL\",\"prompt\":\"ok\",\"stream\":false,\"keep_alive\":\"3h\",\"options\":{\"num_predict\":1}}" \
  >/dev/null 2>&1 &
ok "Carregando $MODEL na memória em segundo plano"

mkdir -p "$ROOT/logs"
cleanup() {
  printf "\nEncerrando o HAPM...\n"
  kill "${BACK_PID:-}" "${FRONT_PID:-}" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

bold "Iniciando backend (porta $BACKEND_PORT)"
cd "$BACKEND"   # the SQLite file is created relative to this folder
"$VENV/bin/python" -m uvicorn main:app --host 127.0.0.1 --port "$BACKEND_PORT" >"$ROOT/logs/backend.log" 2>&1 &
BACK_PID=$!
cd "$ROOT"
for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$BACKEND_PORT/docs" >/dev/null 2>&1 && break; sleep 0.5; done
curl -sf "http://127.0.0.1:$BACKEND_PORT/docs" >/dev/null 2>&1 || { tail -n 30 "$ROOT/logs/backend.log"; fail "O backend não subiu. Log completo em logs/backend.log"; }
ok "Backend no ar"

bold "Iniciando frontend (porta $FRONTEND_PORT)"
cd "$FRONTEND"
npm run dev -- --port "$FRONTEND_PORT" --strictPort >"$ROOT/logs/frontend.log" 2>&1 &
FRONT_PID=$!
cd "$ROOT"
for _ in $(seq 1 40); do curl -sf "http://localhost:$FRONTEND_PORT" >/dev/null 2>&1 && break; sleep 0.5; done
curl -sf "http://localhost:$FRONTEND_PORT" >/dev/null 2>&1 || { tail -n 30 "$ROOT/logs/frontend.log"; fail "O frontend não subiu. Log completo em logs/frontend.log"; }
ok "Frontend no ar"

open "http://localhost:$FRONTEND_PORT"
bold "HAPM rodando em http://localhost:$FRONTEND_PORT"
echo "  Logs: logs/backend.log e logs/frontend.log"
echo "  Para encerrar: Ctrl + C nesta janela."
wait
