#!/usr/bin/env bash
# Installazione di J.A.R.V.I.S. su macOS / Linux
set -e
cd "$(dirname "$0")"
echo ">> Creo l'ambiente Python..."
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
echo
read -r -p ">> Vuoi installare anche la voce locale Kokoro (circa 400 MB)? [s/N] " k
if [[ "$k" =~ ^[sSyY]$ ]]; then
  pip install -r requirements-kokoro.txt
fi
chmod +x start.sh
echo
echo "✅ Fatto. Ora apri il file .env, inserisci la chiave del cervello e lancia ./start.sh"
