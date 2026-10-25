#!/usr/bin/env bash
# Inicia o MediaGrabber usando o ambiente virtual do projeto.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo "Ambiente virtual não encontrado. Execute primeiro: ./scripts/install.sh" >&2
  exit 1
fi

exec .venv/bin/python -m mediagrabber "$@"
