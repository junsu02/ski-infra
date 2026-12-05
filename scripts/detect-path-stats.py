"""저장된 pose.npz로 작업마다 검출 경로별 실행 횟수를 센다.

track.py는 프레임마다 직전 위치 주변을 tiny 모델로 찾고, 놓치면 놓친 동안 6프레임마다 화면을
3조각으로 나눠 m 모델로 다시 찾는다(3조각 재검색). pose.npz에는 SRC(1=주변 검출, 2=재검색으로 찾음)와
BOX(찾았는지)만 남고 실패한 재검색은 남지 않으므로, 같은 루프를 다시 따라가 재검색 횟수를 센다.

  docker compose exec -T worker python - < scripts/detect-path-stats.py

워커 컨테이너의 환경 변수로 DB와 객체 저장소에 붙는다. 처리를 마친 작업마다 JSON 한 줄을 찍는다.
120프레임 구간(windows)은 워커 로그의 진행 줄(120프레임마다)과 맞춰 보려고 나눈다.
"""
import io
import json
import os

import boto3
import numpy as np
import psycopg
from botocore.config import Config

WINDOW = 120


def replay(src: np.ndarray, found: np.ndarray, fps: float) -> tuple[np.ndarray, np.ndarray]:
    """track.py 루프를 따라가 프레임마다 tiny 검출과 3조각 재검색이 돌았는지 돌려준다."""
    lost_after = int(round(fps))
    box_set, miss = False, 0
    tiny, tile = np.zeros(len(src), bool), np.zeros(len(src), bool)
    for i in range(len(src)):
        tiny[i] = box_set
        tile[i] = src[i] != 1 and miss % 6 == 0
        if found[i]:
            box_set, miss = True, 0
        else:
            miss += 1
            box_set = box_set and miss <= lost_after
    if (src[~tile] == 2).any():
        raise SystemExit('재검색으로 찾은 프레임이 재구성과 맞지 않는다: track.py 루프가 바뀌었는지 확인')
    return tiny, tile


def main() -> None:
    s3 = boto3.client(
        's3',
        endpoint_url=os.environ['S3_ENDPOINT'],
        aws_access_key_id=os.environ['S3_ACCESS_KEY'],
        aws_secret_access_key=os.environ['S3_SECRET_KEY'],
        region_name=os.environ.get('S3_REGION', 'us-east-1'),
        config=Config(s3={'addressing_style': 'path'},
                      request_checksum_calculation='when_required',
                      response_checksum_validation='when_required'),
    )
    with psycopg.connect(os.environ['DATABASE_URL']) as db:
        rows = db.execute(
            "SELECT j.id, j.size_bytes, (j.stage_seconds->>'pose')::float, a.pose_key FROM jobs j "
            "JOIN artifacts a ON a.video_sha256 = j.video_sha256 AND a.pipeline_version = j.pipeline_version "
            "WHERE j.status = 'done' AND j.stage_seconds ? 'pose' ORDER BY j.finished_at").fetchall()
    for job, size, pose_s, pose_key in rows:
        obj = s3.get_object(Bucket=os.environ['S3_BUCKET'], Key=pose_key)
        d = np.load(io.BytesIO(obj['Body'].read()))
        src, found, fps = d['SRC'], np.isfinite(d['BOX'][:, 0]), float(d['fps'])
        tiny, tile = replay(src, found, fps)
        pose, n = src > 0, len(src)
        print(json.dumps({
            'job': str(job), 'video_bytes': size, 'frames': n, 'size': f"{int(d['W'])}x{int(d['H'])}",
            'fps': round(fps, 2), 'detected': round(float(found.mean()), 4),
            'tiny_runs': int(tiny.sum()), 'tile_searches': int(tile.sum()), 'tile_found': int((src == 2).sum()),
            'pose_runs': int(pose.sum()), 'pose_rejected': int((pose & ~found).sum()), 'pose_stage_s': pose_s,
            'windows': [[a, int(tile[a:a + WINDOW].sum()), int(pose[a:a + WINDOW].sum())]
                        for a in range(0, n - n % WINDOW, WINDOW)],
        }, ensure_ascii=False))


if __name__ == '__main__':
    main()
