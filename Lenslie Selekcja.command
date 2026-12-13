#!/bin/bash
# Lenslie Selekcja – dwuklik uruchamia program. Program sam sprawdza i pobiera nowe wersje przy starcie.
cd "$(dirname "$0")"
UV="$HOME/.local/bin/uv"
if [ ! -x "$UV" ]; then
  echo "Instaluję uv (jednorazowo)…"; curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export LS_LAUNCHER=1
while :; do
  "$UV" run --quiet --script selekcja.py
  [ $? -eq 75 ] || break   # 75 = pobrano nową wersję, uruchom ponownie
done
