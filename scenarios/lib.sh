# shellcheck shell=bash
# 시나리오 공통(source로 읽는다). 내 Solid Cloud 클러스터에만 쓴다.
#  - submit <영상>: 업로드 → 접수. 작업 ID를 출력한다. 조회 토큰은 쓰고 버린다(어디에도 적지 않는다)
#  - sql <문장>: 운영 DB(주 서버)에 postgres로 묻는다
#  - ssh_node <노드 이름> <명령>: terraform output의 접속 명령으로 노드에 들어간다
#  - jobs_report <ID 파일>: 작업별 상태·시도 수·리포트 시간(접수 → 완료)
: "${KUBECONFIG:?KUBECONFIG를 지정한다}"
API=${API:-$(terraform -chdir=terraform output -raw service_url)}
SSH_KEY=${SSH_KEY:-$HOME/.ssh/ski-infra}

log() { echo "$(date +%T) $*" | tee -a "$EV"; }
k() { kubectl -n ski "$@"; }
field() { python3 -c "import json, sys; print(json.load(sys.stdin)$1)"; }

submit() {
  local v=$1 size resp id token url
  size=$(wc -c <"$v" | tr -d ' ')
  resp=$(curl -k -fsS -X POST "$API/api/uploads" -H 'Content-Type: application/json' -d "{\"sizeBytes\": $size}")
  id=$(printf '%s' "$resp" | field "['jobId']")
  token=$(printf '%s' "$resp" | field "['token']")
  url=$(printf '%s' "$resp" | field "['uploadUrl']")
  curl -k -fsS -X PUT -H 'Content-Type: video/mp4' --data-binary "@$v" "$url" >/dev/null
  curl -k -fsS -X POST "$API/api/jobs/$id/submit?token=$token" >/dev/null
  echo "$id"
}

sql() {
  local p
  p=$(k get cluster ski-db -o jsonpath='{.status.currentPrimary}')
  k exec "$p" -c postgres -- psql -tA -F' ' -d ski -c "$1"
}

ssh_node() {
  local c
  c=$(terraform -chdir=terraform output -json nodes | python3 -c "import json,sys;print(json.load(sys.stdin)[sys.argv[1]]['ssh'])" "$1")
  eval "$c -i \"$SSH_KEY\" -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new \"\$2\""
}

# ID 파일(한 줄에 하나)의 작업을 j1, j2 … 순서 이름으로 보여 준다(작업 ID는 기록에 남기지 않는다)
ids_sql() { sed "s/.*/'&'/" "$1" | paste -sd, -; }
jobs_report() {
  sql "with x as (select row_number() over (order by submitted_at) n, * from jobs where id in ($(ids_sql "$1")))
       select 'j'||n, status, attempts, coalesce(round(extract(epoch from finished_at - submitted_at))::text, '-')
         from x order by n"
}
