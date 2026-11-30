#!/usr/bin/env bash
# One-time setup on macOS: backend venv, frontend packages and the llama3 model.
set -euo pipefail
source "$(dirname "$0")/_common.sh"
cd "$ROOT"

bold "1/5 Verificando o computador"
ARCH="$(uname -m)"
RAM_GB=$(( $(sysctl -n hw.memsize) / 1073741824 ))
FREE_GB=$(df -g "$ROOT" | awk 'NR==2{print $4}')
[ "$ARCH" = "arm64" ] && ok "Apple Silicon ($ARCH)" || warn "Mac Intel ($ARCH): o llama3 vai rodar na CPU e a priorização pode levar alguns minutos"
[ "$RAM_GB" -ge 16 ] && ok "Memória: ${RAM_GB} GB" || warn "Memória: ${RAM_GB} GB. Feche outros programas antes de usar o HAPM"
[ "$FREE_GB" -ge 8 ] && ok "Espaço livre: ${FREE_GB} GB" || fail "Espaço livre insuficiente (${FREE_GB} GB). São necessários cerca de 8 GB."

bold "2/5 Verificando pré-requisitos"
command -v python3 >/dev/null || fail "Python 3 não encontrado. Instale o Python 3.12: https://www.python.org/downloads/macos/"
# pandas 3, numpy 2.4 and scipy 1.17 (pinned in requirements.txt) need Python 3.11+.
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
  || fail "Python $(python3 -V 2>&1) é antigo (mínimo 3.11). Instale o Python 3.12: https://www.python.org/downloads/macos/"
ok "$(python3 -V)"
command -v node >/dev/null || fail "Node.js não encontrado. Instale a versão LTS: https://nodejs.org"
# Vite 7 requires Node ^20.19 or >=22.12.
node -e 'const [a,b]=process.versions.node.split(".").map(Number); process.exit((a===20&&b>=19)||(a===22&&b>=12)||a>=23 ? 0 : 1)' \
  || fail "Node $(node -v) não é compatível (mínimo 20.19 ou 22.12). Instale a versão LTS: https://nodejs.org"
ok "Node $(node -v)"
command -v ollama >/dev/null || fail "Ollama não encontrado. Instale em https://ollama.com/download/mac e abra o aplicativo uma vez."
ok "Ollama $(ollama -v 2>/dev/null | awk '{print $NF}')"

bold "3/5 Backend (Python)"
[ -d "$VENV" ] || python3 -m venv "$VENV"
"$VENV/bin/python" -m pip install --upgrade pip --quiet
"$VENV/bin/python" -m pip install -r "$BACKEND/requirements.txt" --quiet
ok "Dependências do backend instaladas"

bold "4/5 Frontend (Node)"
cd "$FRONTEND"
if [ -f package-lock.json ]; then npm ci --no-audit --no-fund --loglevel=error; else npm install --no-audit --no-fund --loglevel=error; fi
ok "Dependências do frontend instaladas"
cd "$ROOT"

bold "5/5 Modelo de linguagem ($MODEL)"
ensure_ollama
if model_present; then ok "$MODEL já está baixado"
else
  warn "Baixando $MODEL (cerca de 4,7 GB). Use uma conexão estável."
  ollama pull "$MODEL"
  ok "$MODEL baixado"
fi

bold "Pronto. Para abrir o HAPM: bash scripts/start_mac.sh"
