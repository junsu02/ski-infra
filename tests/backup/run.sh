#!/usr/bin/env bash
# 백업·복원 시험 (리포트 5.4, EVIDENCE 4.4). 운영 DB는 되돌리지 않고, 백업에서 새 DB(ski-db-restore)를 만들어 확인한다.
#
#  1. 운영 DB에 시험 표(backup_probe)를 만들고 1초에 1행씩 WRITE_S초 쓴다. 그동안 2초마다 WAL 보관 상태(pg_stat_archiver)를 적는다
#  2. 목표 시각 T를 정하고, WAL이 올라가도록 75초 기다린다(archive_timeout 60초)
#  3. 백업에서 T 시각까지 되감은 새 DB를 만든다 → 준비될 때까지 = RTO
#  4. 복원된 행 수가 T까지 쓴 행 수와 같은지 본다
#  RPO: 주 서버가 통째로 사라지면 아직 보관되지 않은 WAL만 잃는다. 1에서 기록한 보관 시각 사이의 최대 간격이 최악 RPO다
#  끝나면 ski-db-restore와 시험 표를 지운다(KEEP=1이면 남긴다)
#
#   export KUBECONFIG=~/.kube/ski-infra.yaml
#   tests/backup/run.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${KUBECONFIG:?KUBECONFIG를 지정한다}"
D=${DATE:-$(date +%F)}
OUT=tests/backup
EV=$OUT/$D-events.txt AR=$OUT/$D-archiver.txt
WRITE_S=${WRITE_S:-300}
: >"$EV"; : >"$AR"

log() { echo "$(date +%T) $*" | tee -a "$EV"; }
k() { kubectl -n ski "$@"; }
P=$(k get cluster ski-db -o jsonpath='{.status.currentPrimary}')
sql() { k exec "$P" -c postgres -- psql -tA -d ski -v ON_ERROR_STOP=1 -c "$1"; }

# 0. 기본 백업
log "주 서버 $P, 기본 백업: $(k get backup -o jsonpath='{range .items[*]}{.metadata.name}={.status.phase} {end}')"
phases=$(k get backup -o jsonpath='{.items[*].status.phase}')
[[ $phases == *completed* ]] || { log "완료된 기본 백업이 없다"; exit 1; }

# 1. 쓰기와 WAL 보관 기록
sql "create table if not exists backup_probe(id serial primary key, t timestamptz not null default clock_timestamp())" >/dev/null
(
  while :; do
    sql "select to_char(clock_timestamp(),'HH24:MI:SS'), last_archived_wal, to_char(last_archived_time,'HH24:MI:SS'), failed_count from pg_stat_archiver" >>"$AR" 2>/dev/null || true
    sleep 2
  done
) &
S=$!
trap 'kill $S 2>/dev/null || true' EXIT
log "1. 쓰기 시작: ${WRITE_S}초, 1초에 1행"
sql "do \$\$ begin for i in 1..$WRITE_S loop insert into backup_probe default values; commit; perform pg_sleep(1); end loop; end \$\$" >/dev/null
T=$(sql "select to_char(clock_timestamp(),'YYYY-MM-DD HH24:MI:SS.USOF')")
N=$(sql "select count(*) from backup_probe where t <= '$T'")
log "2. 목표 시각 $T, 그때까지 쓴 행 $N. WAL 보관을 75초 기다린다"
sleep 75
kill $S 2>/dev/null || true

# 3. 복원
log "3. 복원 시작(ski-db-restore)"
t0=$SECONDS
TARGET_TIME="$T" envsubst <$OUT/restore.yaml | k apply -f - >/dev/null
until [[ $(k get cluster ski-db-restore -o jsonpath='{.status.readyInstances}' 2>/dev/null) == 1 ]]; do
  ((SECONDS - t0 > 1200)) && { log "시간 초과: 복원 DB가 20분 안에 준비되지 않았다"; exit 1; }
  sleep 2
done
RTO=$((SECONDS - t0))
log "3. 복원 DB 준비: ${RTO}초"

# 4. 확인
R=$(k exec ski-db-restore-1 -c postgres -- psql -tA -d ski -c "select count(*) || ' ' || to_char(max(t),'HH24:MI:SS') from backup_probe")
J=$(k exec ski-db-restore-1 -c postgres -- psql -tA -d ski -c "select count(*) from jobs")
log "4. 복원된 시험 행 ${R% *}개(마지막 ${R#* }), 기대 $N개. jobs 행 $J개"

# RPO: WAL 보관 시각 간격
python3 - "$AR" <<'EOF' | tee -a "$EV"
import sys, datetime
ts = []
for line in open(sys.argv[1]):
    p = line.strip().split("|")
    if len(p) == 4 and p[2] and p[2] not in ts:
        ts.append(p[2])
t = [datetime.datetime.strptime(x, "%H:%M:%S") for x in ts]
gaps = [(b - a).seconds for a, b in zip(t, t[1:])]
print(f"{datetime.datetime.now():%H:%M:%S} RPO: WAL 보관 {len(t)}번, 간격 최대 {max(gaps) if gaps else '-'}초 평균 {sum(gaps)/len(gaps) if gaps else 0:.0f}초 (최악 RPO = 최대 간격)")
EOF

if [[ ${KEEP:-0} != 1 ]]; then
  k delete cluster ski-db-restore --wait=true >/dev/null
  sql "drop table backup_probe" >/dev/null
  log "정리: ski-db-restore와 시험 표를 지웠다"
fi
log "끝"
