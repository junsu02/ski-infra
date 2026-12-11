#!/usr/bin/env bash
# 시나리오 S1: 분석 중에 워커 노드 1대가 멈춘다(SPEC 6장). 내 Solid Cloud 클러스터에만 쓴다.
#   scenarios/S1/run.sh v1|v2 <영상>...   (영상은 저장소 밖, 서로 다른 파일이어야 포즈 결과 재사용이 없다)
#  1. 영상 N개를 접수한다(워커 2개라 2개가 돌고 나머지는 기다린다)
#  2. 작업을 잡은 워커가 있는 노드를 고르고, 30초 뒤 그 노드의 k3s와 파드를 모두 끈다(k3s-killall.sh)
#  3. OBSERVE_S초 동안 10초마다 작업 상태를 적는다 → 노드를 되살린다 → 모두 끝나거나 AFTER_S초까지 더 적는다
# 남기는 것: scenarios/S1/<라벨>-events.txt(사건), <라벨>-jobs.txt(10초마다 작업 상태). 작업 ID·토큰·IP는 적지 않는다
set -euo pipefail
cd "$(dirname "$0")/../.."
LABEL=${1:?v1 또는 v2}; shift
(($# > 0)) || { echo "영상 파일을 준다" >&2; exit 1; }
OUT=scenarios/S1
EV=$OUT/$LABEL-events.txt JT=$OUT/$LABEL-jobs.txt
OBSERVE_S=${OBSERVE_S:-600} AFTER_S=${AFTER_S:-900}
: >"$EV"; : >"$JT"
# shellcheck source=scenarios/lib.sh
. scenarios/lib.sh
IDS=$(mktemp)
trap 'rm -f "$IDS"' EXIT

snapshot() {
  { echo "== $(date +%T) 노드: $(kubectl get nodes --no-headers | awk '$1~/worker/{print $1"="$2}' | tr '\n' ' ')"
    jobs_report "$IDS"; } >>"$JT"
}

log "S1 $LABEL 시작: 영상 $#개 접수, 워커 이미지 $(k get deploy ski-worker -o jsonpath='{.spec.template.spec.containers[0].image}' | sed 's/.*://')"
for v in "$@"; do submit "$v" >>"$IDS"; done
log "접수 끝: $(wc -l <"$IDS" | tr -d ' ')개"

# 2. 작업을 잡은 워커와 그 노드
until w=$(sql "select worker_id from jobs where id in ($(ids_sql "$IDS")) and status='running' order by started_at limit 1") && [[ -n $w ]]; do sleep 2; done
node=$(k get pod "$w" -o jsonpath='{.spec.nodeName}')
log "처리 중인 워커 $w ($node). 30초 뒤 이 노드를 멈춘다"
snapshot; sleep 30; snapshot
log "장애: $node의 k3s·파드를 끈다(k3s-killall.sh)"
out=$(ssh_node "$node" 'sudo /usr/local/bin/k3s-killall.sh >/dev/null 2>&1; echo killed' 2>&1 || true)
[[ $out == *killed* ]] || { log "노드에 들어가지 못해 장애를 넣지 못했다"; exit 1; }
t0=$SECONDS
nr_logged=0
while ((SECONDS - t0 < OBSERVE_S)); do
  sleep 10; snapshot
  if ((nr_logged == 0)) && [[ $(kubectl get node "$node" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}') != True ]]; then
    log "노드 NotReady 탐지 (장애 뒤 $((SECONDS - t0))초)"; nr_logged=1
  fi
done
log "노드 되살림(systemctl start k3s-agent), 장애 뒤 $((SECONDS - t0))초"
ssh_node "$node" 'sudo systemctl start k3s-agent'
t1=$SECONDS
while ((SECONDS - t1 < AFTER_S)); do
  sleep 10; snapshot
  left=$(sql "select count(*) from jobs where id in ($(ids_sql "$IDS")) and status in ('queued','running')")
  [[ $left == 0 ]] && break
done
log "결과(이름 상태 시도수 리포트시간초):"
jobs_report "$IDS" | tee -a "$EV"
log "끝"
