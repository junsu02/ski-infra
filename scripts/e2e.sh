#!/bin/sh
# 업로드 → 접수 → 분석 → 리포트·결과 영상·참고 점수를 한 번 돌리고 걸린 시간을 찍는다.
#   scripts/e2e.sh <영상.mp4> [입구 주소, 기본 http://localhost:8080(web)]
#   RECORD=tests/baseline/<파일>.jsonl NOTE="측정 조건" scripts/e2e.sh <영상.mp4>   # 결과를 JSON 한 줄로 쌓는다
#   INSECURE=1 scripts/e2e.sh <영상.mp4> https://<서비스 주소>   # 클러스터: Traefik 자체 서명 인증서라 검증을 끈다
# 영상은 저장소 밖에 둔다(CLAUDE.md 규칙 4). 조회 토큰과 영상 파일 이름은 기록하지 않는다.
# 결과 화면 링크에는 토큰이 들어 있어서 터미널에만 찍고 RECORD 파일에는 넣지 않는다. 기록의 주소는 localhost가 아니면 가린다.
set -eu
video=$1
api=${2:-http://localhost:8080}
k=${INSECURE:+-k} # 비어 있으면 인자가 사라지도록 아래에서 따옴표 없이 쓴다
size=$(wc -c < "$video" | tr -d ' ')
field() { python3 -c "import json, sys; print(json.load(sys.stdin)$1)"; }

t0=$(date +%s)
resp=$(curl $k -fsS -X POST "$api/api/uploads" -H 'Content-Type: application/json' -d "{\"sizeBytes\": $size}")
id=$(printf '%s' "$resp" | field "['jobId']")
token=$(printf '%s' "$resp" | field "['token']")
url=$(printf '%s' "$resp" | field "['uploadUrl']")
curl $k -fsS -X PUT -H 'Content-Type: video/mp4' --data-binary "@$video" "$url" > /dev/null
t1=$(date +%s)
curl $k -fsS -X POST "$api/api/jobs/$id/submit?token=$token" > /dev/null
echo "작업 $id 접수: 영상 $((size / 1024))KB, 업로드 $((t1 - t0))초"
echo "결과 화면: $api/#/jobs/$id/$token"

while :; do
  r=$(curl $k -fsS "$api/api/jobs/$id?token=$token")
  st=$(printf '%s' "$r" | field "['status']")
  case $st in done | failed) break ;; esac
  sleep 3
done
t2=$(date +%s)
echo "결과 $st: 접수 → 완료 $((t2 - t1))초"
fig=$(printf '%s' "$r" | field "['report']['figures']['inclination']" 2> /dev/null || true)
[ -n "$fig" ] && echo "리포트 그림 URL(inclination) 응답: $(curl $k -s -o /dev/null -w '%{http_code}' "$fig")"
vid=$(printf '%s' "$r" | field "['report']['video']" 2> /dev/null || true)
ov_bytes=""
case $vid in
  http*)
    # 브라우저처럼 앞부분만 범위 요청한다. 206이어야 영상을 앞뒤로 옮겨 볼 수 있다. 영상 내용은 받지 않는다
    res=$(curl $k -s -r 0-1023 -o /dev/null -w '%{http_code} %{content_type} %header{content-range}' "$vid")
    echo "결과 영상 URL 응답(범위 요청): $res"
    ov_bytes=${res##*/}
    case $ov_bytes in '' | *[!0-9]*) ov_bytes="" ;; esac
    ;;
  *) echo "결과 영상: 없음" ;;
esac
dur=""
command -v ffprobe > /dev/null && dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$video" || true)
printf '%s' "$r" | UPLOAD_S=$((t1 - t0)) DONE_S=$((t2 - t1)) VIDEO_BYTES=$size VIDEO_S="$dur" OVERLAY_BYTES="$ov_bytes" API="$api" python3 -c '
import datetime, json, os, sys, re
d = json.load(sys.stdin)
print("단계별 시간(초):", d.get("stageSeconds"))
if d.get("error"):
    print("오류:", d["error"])
a = (d.get("report") or {}).get("analysis") or {}
if a:
    print("턴 정점:", len(a.get("turns", [])), "개, 촬영 품질:", a.get("quality", {}).get("verdict"))
sc = (d.get("report") or {}).get("score") or {}
if sc:  # 이 코드는 셸의 작은따옴표 안에 있어서 작은따옴표를 쓰지 않는다
    parts = ["%s초 %s -%s" % (x.get("t0"), x.get("title"), x.get("points")) for x in sc.get("deductions", [])]
    print("참고 점수:", sc.get("total"), "점(" + str(sc.get("version")) + "), 장면별 감점:", ", ".join(parts) or "없음")
elif d.get("status") == "done":
    print("참고 점수: 없음")
if os.environ.get("RECORD"):
    e = os.environ
    row = {
        "measured_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "note": e.get("NOTE", ""), "api": re.sub(r"//(?!localhost)[^/:]+", "//<서비스 주소>", e["API"]), "platform": e.get("PLATFORM", "linux/amd64"),
        "video_bytes": int(e["VIDEO_BYTES"]), "video_s": round(float(e["VIDEO_S"]), 2) if e.get("VIDEO_S") else None,
        "status": d["status"], "upload_s": int(e["UPLOAD_S"]), "submit_to_done_s": int(e["DONE_S"]),
        "stage_s": d.get("stageSeconds"), "error": d.get("error"),
        "overlay_bytes": int(e["OVERLAY_BYTES"]) if e.get("OVERLAY_BYTES") else None,
        "score_total": sc.get("total"), "score_version": sc.get("version"),
        "score_deductions": len(sc.get("deductions", [])) if sc else None,
    }
    with open(e["RECORD"], "a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("기록:", e["RECORD"])
'
