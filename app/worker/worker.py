"""분석 워커: 작업 테이블(jobs)에서 대기 작업을 가져와 ski-ai 파이프라인을 돌린다.

작업 하나의 흐름
  1. 가져오기  queued → running. FOR UPDATE SKIP LOCKED라 워커 여러 대가 같은 작업을 잡지 않는다.
  2. 영상 받기  객체 저장소의 videos/<작업 ID>.mp4 → 임시 폴더, SHA-256 계산
  3. 재사용     같은 영상의 pose.npz·roll.npz가 artifacts에 있으면 내려받는다.
                run_one은 pose.npz가 있으면 가장 무거운 포즈 추정을 건너뛴다.
  4. 분석       pipeline.run.run_one (CPU FP32)
  5. 올리기     results/<작업 ID>/ 에 analysis.json·그림, artifacts/<SHA-256>/<파이프라인 버전>/ 에 pose.npz·roll.npz
  6. 기록       done 또는 failed와 단계별 시간(stage_seconds)

v1에는 리스가 없다. 작업을 잡은 워커가 죽으면 그 작업은 running으로 남는다(시나리오 S1에서 고친다).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import signal
import socket
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import boto3
import psycopg
from botocore.config import Config
from prometheus_client import Counter, Gauge, Histogram, start_http_server
from psycopg.types.json import Jsonb

import pipeline.run as P

log = logging.getLogger('worker')

# 원본 커밋 + 과제용 변경 차수. 파이프라인 코드를 바꾸면 올린다(pipeline/SOURCE.md). 중간 산출물 재사용 키에 들어간다
PIPELINE_VERSION = os.environ.get('PIPELINE_VERSION', 'ski-ai-97d7bd7.infra1')
WORKER_ID = os.environ.get('WORKER_ID') or socket.gethostname()
POLL_SECONDS = float(os.environ.get('POLL_SECONDS', '2'))
FIGURES = ('inclination', 'form', 'tiles', 'roll', 'roll_check')

JOBS = Counter('worker_jobs_total', '끝낸 작업 수', ['result'])
STAGE = Histogram('worker_stage_seconds', '단계별 처리 시간(초)', ['stage'],
                  buckets=(1, 2, 5, 10, 20, 30, 60, 120, 300, 600, 1200, 1800))
REUSE = Counter('worker_artifact_lookups_total', '중간 산출물(pose·roll) 재사용 조회', ['hit'])
BUSY = Gauge('worker_busy', '작업을 처리 중이면 1')

_stop = False
_timings: dict[str, float] = {}


def _timed(stage: str, fn):
    """파이프라인 함수를 감싸 걸린 시간을 잰다. 파이프라인 파일은 바꾸지 않는다."""
    def wrapper(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            _timings[stage] = _timings.get(stage, 0.0) + time.perf_counter() - t0
    return wrapper


# run_one은 T.track·C.estimate·A.analyze·F.<그림>을 모듈 속성으로 부르므로, 속성을 바꿔 끼우면 시간이 잡힌다.
P.T.track = _timed('pose', P.T.track)
P.C.estimate = _timed('roll', P.C.estimate)
P.A.analyze = _timed('analysis', P.A.analyze)
for _name in FIGURES:
    setattr(P.F, _name, _timed('figures', getattr(P.F, _name)))


def _rounded() -> dict[str, float]:
    return {k: round(v, 2) for k, v in _timings.items()}


def s3_client():
    return boto3.client(
        's3',
        endpoint_url=os.environ['S3_ENDPOINT'],
        aws_access_key_id=os.environ['S3_ACCESS_KEY'],
        aws_secret_access_key=os.environ['S3_SECRET_KEY'],
        region_name=os.environ.get('S3_REGION', 'us-east-1'),
        # S3 호환 저장소에 맞춰, 필요한 요청에서만 체크섬을 계산·검증한다(API와 같은 설정)
        config=Config(s3={'addressing_style': 'path'}, retries={'max_attempts': 3},
                      request_checksum_calculation='when_required', response_checksum_validation='when_required'),
    )


CLAIM = """
UPDATE jobs SET status = 'running', worker_id = %(w)s, started_at = now(), attempts = attempts + 1
 WHERE id = (SELECT id FROM jobs WHERE status = 'queued'
              ORDER BY submitted_at FOR UPDATE SKIP LOCKED LIMIT 1)
RETURNING id, video_key
"""


def claim(db: psycopg.Connection):
    with db.cursor() as cur:
        cur.execute(CLAIM, {'w': WORKER_ID})
        return cur.fetchone()


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def process(db: psycopg.Connection, s3, bucket: str, job_id, video_key: str) -> None:
    with tempfile.TemporaryDirectory(prefix='job-') as tmp:
        work = Path(tmp)
        video = work / f'{job_id}.mp4'
        out = work / str(job_id)  # run_one은 <out>/<영상 이름>/ 에 쓴다
        out.mkdir()

        t0 = time.perf_counter()
        s3.download_file(bucket, video_key, str(video))
        sha = sha256_of(video)
        _timings['download'] = time.perf_counter() - t0

        with db.cursor() as cur:
            cur.execute('SELECT pose_key, roll_key FROM artifacts WHERE video_sha256 = %s AND pipeline_version = %s',
                        (sha, PIPELINE_VERSION))
            hit = cur.fetchone()
        REUSE.labels(hit='true' if hit else 'false').inc()
        if hit:
            s3.download_file(bucket, hit[0], str(out / 'pose.npz'))
            if hit[1]:
                s3.download_file(bucket, hit[1], str(out / 'roll.npz'))

        P.run_one(str(video), SimpleNamespace(out=str(work), force=False, no_roll=False, cpu=True,
                                              render=False, view='behind'))

        t0 = time.perf_counter()
        prefix = f'results/{job_id}/'
        for name in ('analysis.json', *(f'{n}.png' for n in FIGURES)):
            p = out / name
            if p.exists():
                ctype = 'application/json' if name.endswith('.json') else 'image/png'
                s3.upload_file(str(p), bucket, prefix + name, ExtraArgs={'ContentType': ctype})
        if not hit:  # 버전마다 따로 둔다. 같은 키에 쓰면 다른 버전의 artifacts 행이 바뀐 파일을 가리킨다
            pose_key = f'artifacts/{sha}/{PIPELINE_VERSION}/pose.npz'
            roll_key = f'artifacts/{sha}/{PIPELINE_VERSION}/roll.npz' if (out / 'roll.npz').exists() else None
            s3.upload_file(str(out / 'pose.npz'), bucket, pose_key)
            if roll_key:
                s3.upload_file(str(out / 'roll.npz'), bucket, roll_key)
            with db.cursor() as cur:
                cur.execute('INSERT INTO artifacts (video_sha256, pipeline_version, pose_key, roll_key) '
                            'VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING',
                            (sha, PIPELINE_VERSION, pose_key, roll_key))
        _timings['upload'] = time.perf_counter() - t0

        with db.cursor() as cur:
            cur.execute("UPDATE jobs SET status = 'done', finished_at = now(), video_sha256 = %s, result_prefix = %s, "
                        'pipeline_version = %s, stage_seconds = %s WHERE id = %s',
                        (sha, prefix, PIPELINE_VERSION, Jsonb(_rounded()), job_id))


def fail(db: psycopg.Connection, job_id, err: Exception) -> None:
    with db.cursor() as cur:
        cur.execute("UPDATE jobs SET status = 'failed', finished_at = now(), error = %s, stage_seconds = %s "
                    'WHERE id = %s', (f'{type(err).__name__}: {err}'[:500], Jsonb(_rounded()), job_id))


def _on_term(signum, frame):
    global _stop
    _stop = True  # 하던 작업은 끝내고 멈춘다
    log.info('종료 신호(%s): 지금 작업을 마치면 멈춘다', signum)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    start_http_server(int(os.environ.get('METRICS_PORT', '9100')))
    signal.signal(signal.SIGTERM, _on_term)
    signal.signal(signal.SIGINT, _on_term)
    bucket = os.environ['S3_BUCKET']
    s3 = s3_client()
    with psycopg.connect(os.environ['DATABASE_URL'], autocommit=True) as db:
        log.info('시작 worker_id=%s pipeline=%s', WORKER_ID, PIPELINE_VERSION)
        while not _stop:
            job = claim(db)
            if job is None:
                time.sleep(POLL_SECONDS)
                continue
            job_id, video_key = job
            _timings.clear()
            BUSY.set(1)
            t0 = time.perf_counter()
            try:
                process(db, s3, bucket, job_id, video_key)
                result = 'done'
            except Exception as e:  # 한 작업이 실패해도 워커는 다음 작업으로 넘어간다
                log.exception('작업 실패 %s', job_id)
                fail(db, job_id, e)
                result = 'failed'
            finally:
                BUSY.set(0)
            total = time.perf_counter() - t0
            JOBS.labels(result).inc()
            for stage, sec in _timings.items():
                STAGE.labels(stage).observe(sec)
            STAGE.labels('total').observe(total)
            log.info(json.dumps({'job': str(job_id), 'result': result, 'total_s': round(total, 2),
                                 'stage_s': _rounded()}, ensure_ascii=False))


if __name__ == '__main__':
    main()
