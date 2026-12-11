#!/usr/bin/env bash
# 장애 주입 시험 (리포트 5.2, EVIDENCE 4.2). 내 Solid Cloud 클러스터에만 쓴다.
#
# 화면이 하는 조회(초당 10건, k6 tests/load/api.js)를 걸어 둔 채로 차례로:
#   a. api 파드 1개 삭제
#   b. DB 주 서버 파드 삭제(CloudNativePG가 복제본을 주 서버로 올린다)
#   c. 새 DB 주 서버가 있는 앱 노드의 k3s와 파드를 모두 끈다(k3s-killall.sh). NODE_WAIT초 뒤 되살린다
# 남기는 것(IP·토큰 없음):
#   tests/failover/<날짜>-events.txt    사건 시각
#   tests/failover/<날짜>-watch.txt     2초마다 DB 주 서버·상태, api 준비 수, NotReady 노드
#   tests/failover/<날짜>-timeline.csv  5초마다 성공·실패 요청 수와 p95
# k6 원시 CSV는 URL에 조회 토큰이 있어 저장소 밖(임시 폴더)에 둔다.
#
#   export KUBECONFIG=~/.kube/ski-infra.yaml
#   tests/failover/run.sh
#   STEPS=c DATE=2026-12-11-c2 tests/failover/run.sh   # 노드 장애만 다시(개선 뒤 재측정)
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${KUBECONFIG:?KUBECONFIG를 지정한다}"
D=${DATE:-$(date +%F)}
OUT=tests/failover
EV=$OUT/$D-events.txt W=$OUT/$D-watch.txt TL=$OUT/$D-timeline.csv
TMP=$(mktemp -d)
CSV=$TMP/k6.csv
NODE_WAIT=${NODE_WAIT:-420}
STEPS=${STEPS:-abc}
SSH_KEY=${SSH_KEY:-$HOME/.ssh/ski-infra}
: >"$EV"; : >"$W"

log() { echo "$(date +%T) $*" | tee -a "$EV"; }
k() { kubectl -n ski "$@"; }
primary() { k get cluster ski-db -o jsonpath='{.status.currentPrimary}'; }
ready_db() { k get cluster ski-db -o jsonpath='{.status.readyInstances}'; }
ready_api() { k get deploy ski-api -o jsonpath='{.status.readyReplicas}'; }
node_of() { k get pod "$1" -o jsonpath='{.spec.nodeName}'; }
node_ready() { kubectl get node "$1" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}'; }
ssh_node() {
  local c
  c=$(terraform -chdir=terraform output -json nodes | python3 -c "import json,sys;print(json.load(sys.stdin)[sys.argv[1]]['ssh'])" "$1")
  eval "$c -i \"$SSH_KEY\" -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new \"\$2\""
}
wait_until() { # 설명 제한초 조건함수
  local what=$1 limit=$2; shift 2
  local t0=$SECONDS
  until "$@" 2>/dev/null; do
    ((SECONDS - t0 > limit)) && { log "시간 초과: $what"; return 1; }
    sleep 1
  done
  log "$what ($((SECONDS - t0))초)"
}

# 2초마다 상태 기록
(
  while :; do
    nr=$(kubectl get nodes --no-headers 2>/dev/null | awk '$2!="Ready"{print $1}' | tr '\n' ' ')
    echo "$(date +%T) primary=$(primary 2>/dev/null) phase=\"$(k get cluster ski-db -o jsonpath='{.status.phase}' 2>/dev/null)\" db_ready=$(ready_db 2>/dev/null) api_ready=$(ready_api 2>/dev/null) notready=[${nr% }]" >>"$W"
    sleep 2
  done
) &
WATCH=$!
trap 'kill $WATCH 2>/dev/null; rm -rf "$TMP"' EXIT

TOTAL=$((60 + 300 + NODE_WAIT))
[[ $STEPS == *a* ]] && TOTAL=$((TOTAL + 150))
[[ $STEPS == *b* ]] && TOTAL=$((TOTAL + 180))
log "시작: 초당 10건 조회 ${TOTAL}초, 노드 장애 유지 ${NODE_WAIT}초"
k6 run -q -e BASE_URL="$(terraform -chdir=terraform output -raw service_url)" -e RATES=10 -e STAGE_S=$TOTAL \
  --out csv="$CSV" tests/load/api.js >"$TMP/k6.log" 2>&1 &
K6=$!
sleep 60

# a. api 파드
if [[ $STEPS == *a* ]]; then
pod=$(k get pods -l app.kubernetes.io/name=ski-api -o jsonpath='{.items[0].metadata.name}')
log "a. api 파드 삭제: $pod ($(node_of "$pod"))"
k delete pod "$pod" --wait=false >/dev/null
api_back() { [[ $(ready_api) == 2 ]] && ! k get pod "$pod" >/dev/null 2>&1; }
wait_until "a. api 2개 다시 준비" 180 api_back
sleep 120
fi

# b. DB 주 서버
db_back() { [[ $(ready_db) == 2 ]]; }
if [[ $STEPS == *b* ]]; then
old=$(primary)
log "b. DB 주 서버 파드 삭제: $old ($(node_of "$old"))"
k delete pod "$old" --wait=false >/dev/null
switched() { local p; p=$(primary); [[ -n $p && $p != "$old" ]]; }
wait_until "b. 새 주 서버 지정" 300 switched
log "b. 새 주 서버: $(primary)"
wait_until "b. DB 2개 다시 준비(옛 주 서버가 복제본으로 붙음)" 600 db_back
sleep 120
fi

# c. 앱 노드
p=$(primary); node=$(node_of "$p")
log "c. 앱 노드 장애: $node (DB 주 서버 $p가 있는 노드)의 k3s·파드를 끈다"
out=$(ssh_node "$node" 'sudo /usr/local/bin/k3s-killall.sh >/dev/null 2>&1; echo killed' 2>&1 || true)
[[ $out == *killed* ]] || { log "c. 노드에 들어가지 못해 장애를 넣지 못했다"; exit 1; }
log "c. k3s-killall 끝"
notready() { [[ $(node_ready "$node") != True ]]; }
wait_until "c. 노드 NotReady" 120 notready || true
switched2() { local q; q=$(primary); [[ -n $q && $q != "$p" ]]; }
wait_until "c. DB 새 주 서버 지정" "$NODE_WAIT" switched2 || true
log "c. 이때 주 서버: $(primary), api 준비 $(ready_api)"
sleep 120
log "c. 노드 되살림: systemctl start k3s"
ssh_node "$node" 'sudo systemctl start k3s'
isready() { [[ $(node_ready "$node") == True ]]; }
wait_until "c. 노드 Ready" 300 isready || true
wait_until "c. DB 2개 다시 준비" 600 db_back || true

wait $K6 || true
log "끝"

# 5초 묶음 타임라인(토큰·URL 없이 시각·상태만). 성공 = 2xx
python3 - "$CSV" "$TL" <<'EOF'
import csv, sys, collections, datetime
src, dst = sys.argv[1:]
b = collections.defaultdict(lambda: {"ok": 0, "err": 0, "codes": collections.Counter(), "d": []})
with open(src) as f:
    for r in csv.DictReader(f):
        if r["metric_name"] != "http_req_duration" or r.get("group"):
            continue
        t = int(r["timestamp"]) // 5 * 5
        st = r["status"] or "0"
        x = b[t]
        x["ok" if st.startswith("2") else "err"] += 1
        x["codes"][st] += 1
        x["d"].append(float(r["metric_value"]))
with open(dst, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["time", "ok", "err", "codes", "p95_ms"])
    for t in sorted(b):
        x = b[t]; d = sorted(x["d"])
        w.writerow([datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S"), x["ok"], x["err"],
                    " ".join(f"{k}:{v}" for k, v in sorted(x["codes"].items())), round(d[max(0, int(len(d) * .95) - 1)])])
EOF
log "타임라인: $TL"
