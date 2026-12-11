#!/usr/bin/env bash
# 제출 zip을 만든다: 커밋된 파일만(git archive) 넣으므로 .terraform/, state, 실제 tfvars, .env, 키, 영상은 들어가지 않는다.
#   scripts/make-zip.sh <학번> <이름>   → ../<학번>_<이름>_최종과제.zip (저장소 밖)
set -euo pipefail
cd "$(dirname "$0")/.."
id=${1:?학번} name=${2:?이름}
[[ -z $(git status --porcelain) ]] || { echo "커밋하지 않은 변경이 있다. 먼저 커밋한다" >&2; exit 1; }
out="../${id}_${name}_최종과제.zip"
git archive --format=zip --prefix="${id}_${name}_최종과제/" -o "$out" HEAD
# 들어가면 안 되는 파일이 없는지 확인
if unzip -Z1 "$out" | grep -E '\.tfstate|(^|/)terraform\.tfvars$|(^|/)\.env$|\.pem$|kubeconfig|\.mp4$|\.mov$'; then
  echo "위 파일이 들어갔다. zip을 지운다" >&2; rm -f "$out"; exit 1
fi
gitleaks git --no-banner >/dev/null && echo "gitleaks(이력): 0건"
echo "만들었다: $out ($(du -h "$out" | cut -f1), 파일 $(unzip -Z1 "$out" | wc -l | tr -d ' ')개)"
