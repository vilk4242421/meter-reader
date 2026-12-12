#!/usr/bin/env bash
# =====================================================================
#  Установщик «Оцифровка показаний аналоговых счётчиков»
#  Целевая система: чистая Debian 13, пользователь с sudo.
#  Запуск:  bash install.sh        (единственный ввод — пароль sudo)
#  Или:     curl -fsSL <raw-ссылка на install.sh> | bash
# =====================================================================
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/vilk4242421/meter-reader.git}"   # <-- адрес открытого репозитория команды
BRANCH="${BRANCH:-main}"
INSTALL_DIR="${INSTALL_DIR:-$HOME/meter-reader}"
HTTP_PORT="${HTTP_PORT:-8000}"
HTTPS_PORT="${HTTPS_PORT:-8443}"
AGENT_FALLBACK="${AGENT_FALLBACK:-1}"   # 1 — если агент не справился, поставить эталонные модули из agent/reference
RUN_USER="$(id -un)"

c_ok="\033[1;32m"; c_info="\033[1;34m"; c_warn="\033[1;33m"; c_err="\033[1;31m"; c_end="\033[0m"
step() { echo -e "\n${c_info}==> $*${c_end}"; }
ok()   { echo -e "${c_ok}✔ $*${c_end}"; }
warn() { echo -e "${c_warn}! $*${c_end}"; }
die()  { echo -e "${c_err}✘ $*${c_end}" >&2; exit 1; }

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
  command -v sudo >/dev/null || die "Нужен sudo"
  SUDO="sudo"
  sudo -v || die "Не удалось получить права sudo"
fi

# ---------------------------------------------------------------------
step "1/7 Системные пакеты (apt)"
export DEBIAN_FRONTEND=noninteractive
$SUDO apt-get update -y
$SUDO apt-get install -y --no-install-recommends \
  git ca-certificates curl unzip openssl python3 python3-venv python3-pip \
  libglib2.0-0 libgl1 sqlite3 iproute2 coreutils
ok "Пакеты установлены"

# ---------------------------------------------------------------------
step "2/7 Исходный код из репозитория"
if [ -d "$INSTALL_DIR/.git" ]; then
  git -C "$INSTALL_DIR" fetch --depth 1 origin "$BRANCH"
  git -C "$INSTALL_DIR" reset --hard "origin/$BRANCH"
else
  git clone --depth 1 --branch "$BRANCH" "$REPO_URL" "$INSTALL_DIR"
fi
cd "$INSTALL_DIR"
mkdir -p data
ok "Код в $INSTALL_DIR ($(git rev-parse --short HEAD))"

# ---------------------------------------------------------------------
step "3/7 Python-окружение и зависимости"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip wheel >/dev/null
.venv/bin/pip install -r requirements.txt
.venv/bin/python -c "import cv2, onnxruntime, fastapi; print('OpenCV', cv2.__version__, '| ONNX Runtime', onnxruntime.__version__)"
ok "Зависимости установлены"

# ---------------------------------------------------------------------
step "4/7 ИИ-агент opencode"
export PATH="$HOME/.opencode/bin:$HOME/.npm-global/bin:$PATH"
if ! command -v opencode >/dev/null 2>&1; then
  if ! curl -fsSL https://opencode.ai/install | bash; then
    warn "Официальный установщик недоступен — ставлю opencode через npm"
    $SUDO apt-get install -y --no-install-recommends nodejs npm
    npm config set prefix "$HOME/.npm-global"
    npm install -g opencode-ai
  fi
fi
opencode --version || die "opencode не установился"
ok "opencode установлен"

# ---------------------------------------------------------------------
step "5/7 Автономный запуск opencode: модуль аномалий, экспорт CSV/Excel, справочник приборов"
if bash scripts/run_agent.sh; then
  ok "Агент выполнил задания, приёмочные тесты пройдены"
else
  if [ "$AGENT_FALLBACK" = "1" ]; then
    warn "Агент не справился (лимиты бесплатных моделей или ошибка) — ставлю эталонные модули из agent/reference"
    cp -r agent/reference/app/. app/
    .venv/bin/python -m pytest tests/test_agent_modules.py -q -p no:cacheprovider || die "Эталонные модули не прошли тесты"
    echo "reference" > data/agent-logs/SUCCESS_MODEL
  else
    die "ИИ-агент не выполнил задания. Логи: $INSTALL_DIR/data/agent-logs"
  fi
fi

# ---------------------------------------------------------------------
step "6/7 Проверка приложения (автотесты)"
.venv/bin/python -m pytest tests -q -p no:cacheprovider
ok "Все тесты пройдены"

# ---------------------------------------------------------------------
step "7/7 Сертификат HTTPS (для камеры в мобильном браузере) и служба systemd"
IPS="$(hostname -I 2>/dev/null || true)"
SAN="DNS:localhost,IP:127.0.0.1"
for ip in $IPS; do SAN="$SAN,IP:$ip"; done
if [ ! -f data/cert.pem ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=meter-reader" \
    -addext "subjectAltName=$SAN" -keyout data/key.pem -out data/cert.pem 2>/dev/null
  chmod 600 data/key.pem
fi

make_unit() {  # $1 — имя, $2 — доп. аргументы uvicorn
  $SUDO tee "/etc/systemd/system/$1.service" >/dev/null <<UNIT
[Unit]
Description=Оцифровка показаний счётчиков ($1)
After=network.target

[Service]
User=$RUN_USER
WorkingDirectory=$INSTALL_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=$INSTALL_DIR/.venv/bin/uvicorn app.main:app --host 0.0.0.0 $2 --workers 1 --proxy-headers
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
}
make_unit meter-reader "--port $HTTP_PORT"
make_unit meter-reader-https "--port $HTTPS_PORT --ssl-keyfile $INSTALL_DIR/data/key.pem --ssl-certfile $INSTALL_DIR/data/cert.pem"
$SUDO systemctl daemon-reload
$SUDO systemctl enable --now meter-reader meter-reader-https
$SUDO systemctl restart meter-reader meter-reader-https

for i in $(seq 1 30); do
  curl -fs "http://127.0.0.1:$HTTP_PORT/health" >/dev/null && break
  sleep 1
done
curl -fs "http://127.0.0.1:$HTTP_PORT/health" >/dev/null || die "Сервис не отвечает: journalctl -u meter-reader"

FIRST_IP="$(echo "$IPS" | awk '{print $1}')"
echo -e "\n${c_ok}=====================================================${c_end}"
echo -e "${c_ok} Установка завершена${c_end}"
echo -e " Компьютер:  http://localhost:$HTTP_PORT"
[ -n "$FIRST_IP" ] && echo -e " Телефон:    https://$FIRST_IP:$HTTPS_PORT  (камера; самоподписанный сертификат — подтвердите переход)"
echo -e " Администратор: admin / admin12345  (задаётся METER_ADMIN_PASSWORD до первого запуска)"
echo -e " Модули агента: $(cat data/agent-logs/SUCCESS_MODEL 2>/dev/null)"
echo -e " Логи агента:   $INSTALL_DIR/data/agent-logs"
echo -e "${c_ok}=====================================================${c_end}"
