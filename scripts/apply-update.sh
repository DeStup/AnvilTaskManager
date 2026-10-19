#!/usr/bin/env sh
# Распаковывает update.zip поверх проекта и пересобирает Docker.
# .env, data/, logs/ в архиве нет (не в git) — не затираются.
#
# Использование на хосте (из корня проекта):
#   sh scripts/apply-update.sh
#   sh scripts/apply-update.sh /path/to/update.zip

set -e

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

ZIP="${1:-$ROOT/update.zip}"
if [ ! -f "$ZIP" ]; then
  echo "Нет файла: $ZIP" >&2
  exit 1
fi

echo "Распаковка $ZIP → $ROOT"
unzip -o "$ZIP" -d "$ROOT"

if [ -f "$ROOT/docker-compose.yaml" ] || [ -f "$ROOT/docker-compose.yml" ]; then
  echo "Пересборка контейнера..."
  if command -v docker >/dev/null 2>&1; then
    docker compose up -d --build
  else
    echo "docker не найден — файлы обновлены, перезапусти бота сам." >&2
  fi
else
  echo "docker-compose не найден — файлы обновлены."
fi

echo "Готово."
