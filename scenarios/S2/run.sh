#!/usr/bin/env bash
# 시나리오 S2: 시즌 개막 주말, 업로드가 평소의 10배로 몰린다(SPEC 6장). 내 Solid Cloud 클러스터에만 쓴다.
#   scenarios/S2/run.sh v1|v2 <영상>...   (영상은 저장소 밖, 서로 다른 파일이어야 포즈 결과 재사용이 없다)
#  INTERVAL초마다 영상 하나씩 접수하고, 15초마다 상태별 작업 수·워커 수를 적는다. 모두 끝나거나 LIMIT_S초가 지나면 멈춘다.
# 남기는 것: scenarios/S2/<라벨>-events.txt(사건·요약), <라벨>-timeline.txt(15초마다), <라벨>-jobs.txt(작업별 결과)
# 작업 ID·토큰·IP는 적지 않는다.
set -euo pipefail
cd "$(dirname "$0")/../.."
LABEL=${1:?v1 또는 v2}; shift
(($# > 0)) || { echo "영상 파일을 준다" >&2; exit 1; }
OUT=scenarios/S2
EV=$OUT/$LABEL-events.txt TL=$OUT/$LABEL-timeline.txt JR=$OUT/$LABEL-jobs.txt
INTERVAL=${INTERVAL:-6} LIMIT_S=${LIMIT_S:-2700}
: >"$EV"; : >"$TL"
# shellcheck source=scenarios/lib.sh
. scenarios/lib.sh
IDS=$(mktemp)
trap 'rm -f "$IDS"; kill "${SUB:-}" 2>/dev/null || true' EXIT

line() {
  local c w n
  c=$(sql "select string_agg(status||'='||n, ' ' order by status) from (select status, count(*) n from jobs where id in ($(ids_sql "$IDS")) group by status) s" 2>/dev/null || echo '?')
  w=$(k get deploy ski-worker -o jsonpath='{.status.readyReplicas}/{.spec.replicas}')
  n=$(kubectl get nodes -l role=worker --no-headers | awk '$2=="Ready"' | wc -l | tr -d ' ')
  echo "$(date +%T) 작업[$c] 워커(준비/목표)=$w 워커노드=$n" >>"$TL"
}

log "S2 $LABEL 시작: 영상 $#개를 ${INTERVAL}초마다 접수. 워커 $(k get deploy ski-worker -o jsonpath='{.spec.replicas}')개, 워커 노드 $(kubectl get nodes -l role=worker --no-headers | wc -l | tr -d ' ')대, KEDA $(k get scaledobject ski-worker -o name 2>/dev/null || echo 없음)"
(for v in "$@"; do submit "$v" >>"$IDS"; sleep "$INTERVAL"; done) &
SUB=$!
t0=$SECONDS
until ! kill -0 $SUB 2>/dev/null && [[ -s $IDS ]] && [[ $(sql "select count(*) from jobs where id in ($(ids_sql "$IDS")) and status in ('uploading','queued','running')") == 0 ]]; do
  ((SECONDS - t0 > LIMIT_S)) && { log "시간 초과(${LIMIT_S}초): 남은 작업이 있다"; break; }
  [[ -s $IDS ]] && line
  sleep 15
done
line
log "접수 $(wc -l <"$IDS" | tr -d ' ')개 끝"

# 작업별: 이름, 상태, 대기(접수→시작), 리포트 시간(접수→완료), 처리(시작→완료) 초
sql "with x as (select row_number() over (order by submitted_at) n, * from jobs where id in ($(ids_sql "$IDS")))
     select 'j'||n, status, round(extract(epoch from started_at - submitted_at)),
            round(extract(epoch from finished_at - submitted_at)), round(extract(epoch from finished_at - started_at))
       from x order by n" >"$JR"
python3 - "$JR" <<'EOF' | tee -a "$EV"
import sys
rows = [l.split() for l in open(sys.argv[1]) if l.strip()]
done = [r for r in rows if r[1] == 'done']
rep = sorted(float(r[3]) for r in done)
wait = sorted(float(r[2]) for r in done)
def pct(a, p): return a[min(len(a) - 1, max(0, round(p / 100 * len(a) + .5) - 1))] if a else float('nan')
print(f"완료 {len(done)}/{len(rows)}건, 실패 {sum(r[1] == 'failed' for r in rows)}건")
print(f"리포트 시간(접수→완료) p50 {pct(rep,50)/60:.1f}분 p95 {pct(rep,95)/60:.1f}분 최대 {max(rep)/60:.1f}분" if rep else "완료 없음")
print(f"대기(접수→시작) p50 {pct(wait,50)/60:.1f}분 p95 {pct(wait,95)/60:.1f}분" if wait else "")
EOF
log "끝"
