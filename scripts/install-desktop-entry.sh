#!/usr/bin/env bash
# Cria um atalho no menu de aplicativos do usuário (~/.local/share/applications), sem sudo.
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPS_DIR"

sed "s|@PROJECT_DIR@|$PROJECT_DIR|g" "$PROJECT_DIR/packaging/mediagrabber.desktop" > "$APPS_DIR/mediagrabber.desktop"
chmod 644 "$APPS_DIR/mediagrabber.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS_DIR" || true
echo "Atalho criado em $APPS_DIR/mediagrabber.desktop"
