#!/usr/bin/env bash
# Inicia o MediaGrabber usando o ambiente virtual do projeto.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo "Ambiente virtual não encontrado. Execute primeiro: ./scripts/install.sh" >&2
  exit 1
fi

# Silencia avisos internos do Qt no Wayland (portal/método de entrada) que não afetam o uso.
export QT_LOGGING_RULES="${QT_LOGGING_RULES:-qt.qpa.services=false;qt.qpa.wayland.textinput=false}"

exec .venv/bin/python -m mediagrabber "$@"
