#!/bin/sh
# 로컬 compose용 .env를 무작위 값으로 만든다. 값은 화면에 찍지 않고, .env는 커밋하지 않는다(.gitignore).
# 로컬 컨테이너에서만 쓰는 값이다. 클러스터의 시크릿은 따로 사람이 넣는다.
set -eu
cd "$(dirname "$0")/.."
if [ -f .env ]; then
  echo ".env가 이미 있다. 새로 만들려면 지우고 다시 실행한다."
  exit 0
fi
umask 077
{
  echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
  echo "S3_ACCESS_KEY=$(openssl rand -hex 10)"
  echo "S3_SECRET_KEY=$(openssl rand -hex 24)"
} > .env
echo ".env를 만들었다(로컬 전용 무작위 값, 권한 600)."
