#!/usr/bin/env bash
# Replaces the local database with the demo database (keeps a backup of the current one).
set -euo pipefail
source "$(dirname "$0")/_common.sh"
cd "$ROOT"

DEMO_DB="$ROOT/demo/hapm_demo.db"
TARGET_DB="$BACKEND/hapm_agile.db"
[ -f "$DEMO_DB" ] || fail "Base de demonstração não encontrada em demo/hapm_demo.db"
port_busy "$BACKEND_PORT" && fail "Encerre o HAPM (Ctrl + C na janela do start_mac.sh) antes de carregar a demonstração."

if [ -f "$TARGET_DB" ]; then
  BACKUP="$BACKEND/hapm_agile.backup-$(date +%Y%m%d-%H%M%S).db"
  cp "$TARGET_DB" "$BACKUP"
  ok "Base atual salva em $(basename "$BACKUP")"
fi
cp "$DEMO_DB" "$TARGET_DB"
ok "Base de demonstração carregada"

if [ -d "$ROOT/demo/data" ]; then
  mkdir -p "$BACKEND/data"
  cp "$ROOT/demo/data/"* "$BACKEND/data/"
  ok "Pesos e contexto estratégico da demonstração carregados"
fi
bold "Pronto. Inicie o HAPM: bash scripts/start_mac.sh"
