#!/usr/bin/env bash
# Автономный запуск ИИ-агента opencode (CLI) с заданным промтом.
# Агент реализует: модуль аномалий, экспорт CSV/Excel, страницу справочника приборов.
# Результат проверяется приёмочными тестами; при неудаче — повтор с другой бесплатной моделью.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
export PATH="$HOME/.opencode/bin:$HOME/.npm-global/bin:$PATH"
LOG_DIR="$ROOT/data/agent-logs"
mkdir -p "$LOG_DIR"

MODELS=(${OPENCODE_MODELS:-opencode/deepseek-v4.1-flash-free opencode/glm-5.3-flash-free opencode/minimax-m3.1-flash-free opencode/longcat-2.5-free opencode/mimo-v2.6-flash-free})
TIMEOUT="${AGENT_TIMEOUT:-1500}"
PROMPT="$(cat agent/PROMPT.md)"
# разрешаем агенту правки и команды без интерактивных вопросов
export OPENCODE_CONFIG_CONTENT='{"permission":{"edit":"allow","bash":"allow","webfetch":"deny","external_directory":"deny"}}'

AGENT_FILES=(app/services/anomalies.py app/services/export.py app/templates/devices.html app/static/js/devices.js)

check() { .venv/bin/python -m pytest tests/test_agent_modules.py -q -p no:cacheprovider >"$LOG_DIR/pytest_$1.log" 2>&1; }

if ! command -v opencode >/dev/null 2>&1; then
  echo "[agent] opencode не найден" >&2
  exit 2
fi
echo "[agent] opencode $(opencode --version 2>/dev/null)"

for model in "${MODELS[@]}"; do
  name="${model//\//_}"
  echo "[agent] Модель: $model (тайм-аут ${TIMEOUT} с)"
  # каждая попытка начинается с исходных заготовок
  git checkout -- "${AGENT_FILES[@]}" 2>/dev/null || true
  timeout "$TIMEOUT" opencode run -m "$model" "$PROMPT" </dev/null >"$LOG_DIR/opencode_$name.log" 2>&1
  code=$?
  echo "[agent] opencode завершился с кодом $code, лог: $LOG_DIR/opencode_$name.log"
  if check "$name"; then
    echo "[agent] Приёмочные тесты пройдены — модули реализованы агентом ($model)"
    echo "$model" > "$LOG_DIR/SUCCESS_MODEL"
    exit 0
  fi
  echo "[agent] Тесты не пройдены (см. $LOG_DIR/pytest_$name.log), пробую следующую модель"
done

echo "[agent] Ни одна модель не прошла приёмочные тесты" >&2
exit 1
