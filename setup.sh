#!/usr/bin/env bash
# 胃安 · 一键启动（患者端 + 医生端 + 问诊服务，同一个 8080 端口）
# Codespaces / 云服务器 / Linux 用法： bash setup.sh
set -e
cd "$(dirname "$0")"

export CLINIC_PATIENT_DIR="$PWD/patient"
export CLINIC_DOCTOR_DIR="$PWD/doctor"

PY=python
command -v python >/dev/null 2>&1 || PY=python3

echo "=== 胃安 · 启动问诊服务 ==="
$PY --version
echo

if [ -f /tmp/clinic.log ]; then mv /tmp/clinic.log /tmp/clinic.log.old; fi
nohup $PY backend/main.py > /tmp/clinic.log 2>&1 &
sleep 3

echo "--- 启动日志（最后 12 行）---"
tail -n 12 /tmp/clinic.log || true
echo "---------------------------"
echo

if [ -n "$CODESPACE_NAME" ]; then
  DOMAIN="${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
  BASE="https://${CODESPACE_NAME}-8080.${DOMAIN}"
  echo "把 8080 端口设为 Public 后，手机/其他网络用这两个地址："
  echo
  echo "  患者端： $BASE/"
  echo "  医生端： $BASE/doctor/"
else
  IP=$(hostname -I 2>/dev/null | awk '{print $1}')
  echo "本机：  http://127.0.0.1:8080/    医生端 http://127.0.0.1:8080/doctor/"
  [ -n "$IP" ] && echo "局域网：http://$IP:8080/    医生端 http://$IP:8080/doctor/"
fi
echo
echo "停止： pkill -f 'backend/main.py'"
echo "日志： tail -f /tmp/clinic.log"
