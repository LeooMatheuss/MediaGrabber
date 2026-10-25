#!/usr/bin/env bash
# Instala o MediaGrabber em um ambiente virtual Python (sem privilégios de administrador).
# Uso: ./scripts/install.sh [--dev]
set -euo pipefail

cd "$(dirname "$0")/.."

if ! command -v python3 >/dev/null; then
  echo "python3 não encontrado. Instale com: sudo apt install python3 python3-venv" >&2
  exit 1
fi

PYVER=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Python 3.11 ou superior é necessário (encontrado: $PYVER)." >&2
  exit 1
fi

if ! python3 -c 'import venv, ensurepip' 2>/dev/null; then
  echo "O módulo venv não está disponível. Instale com: sudo apt install python3-venv" >&2
  exit 1
fi

if [ ! -d .venv ]; then
  echo "Criando ambiente virtual em .venv…"
  python3 -m venv .venv
fi

echo "Instalando dependências fixadas…"
.venv/bin/pip install --quiet --upgrade pip
if [ "${1:-}" = "--dev" ]; then
  .venv/bin/pip install --quiet -r requirements-dev.txt
else
  .venv/bin/pip install --quiet -r requirements.txt
fi

echo
if ! command -v ffmpeg >/dev/null; then
  echo "AVISO: FFmpeg não encontrado. Para extração de áudio e mescla de alta qualidade instale:"
  echo "       sudo apt install ffmpeg"
fi
if ! command -v node >/dev/null && ! command -v deno >/dev/null; then
  echo "AVISO: nenhum runtime JavaScript encontrado (necessário para o YouTube). Instale um deles:"
  echo "       sudo apt install nodejs"
fi

echo
.venv/bin/python -m mediagrabber --check || true
echo
echo "Instalação concluída. Execute: ./run.sh"
