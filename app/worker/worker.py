"""분석 워커: 작업 테이블(jobs)에서 대기 작업을 가져와 ski-ai 파이프라인을 돌린다.

작업 하나의 흐름
  1. 가져오기  queued → running. FOR UPDATE SKIP LOCKED라 워커 여러 대가 같은 작업을 잡지 않는다.
  2. 영상 받기  객체 저장소의 videos/<작업 ID>.mp4 → 임시 폴더, SHA-256 계산
  3. 확인       영상을 열 수 있는지, 길이가 MAX_VIDEO_SECONDS(60초) 이하인지. API는 영상을 열지 않아 여기서 막는다
  4. 재사용     같은 영상의 pose.npz·roll.npz가 artifacts에 있으면 내려받는다.
                run_one은 pose.npz가 있으면 가장 무거운 포즈 추정을 건너뛴다.
  5. 분석       pipeline.run.run_one (CPU FP32)
  6. 점수       analysis.json으로 참고 점수와 장면별 감점 score.json (scoring.py, 임시 기준). 실패해도 리포트는 낸다
  6b. 코치      score.json을 학교 LLM에 보내 요약·고칠 점 coach.json (coach.py). 숫자와 감점 문구만 보낸다.
                LLM_API_KEY가 없으면 건너뛰고, 실패해도 리포트는 낸다
  7. 결과 영상  관절·기울기·턴을 원본 위에 그린 overlay.mp4 (pipeline.render, ffmpeg). 실패해도 리포트는 낸다
  8. 올리기     results/<작업 ID>/ 에 analysis.json·score.json·coach.json·그림, videos/<작업 ID>.overlay.mp4 에 결과 영상,
                artifacts/<SHA-256>/<파이프라인 버전>/ 에 pose.npz·roll.npz.
                결과 영상은 사람이 보여서 원본과 같은 videos/ 아래에 둔다. 저장소가 30일 뒤 함께 지운다
  9. 기록       done 또는 failed와 단계별 시간(stage_seconds)

실패 문구(jobs.error)는 화면에 그대로 보인다. 사용자가 영상을 바꿔서 고칠 수 있는 실패(UserError)는 고치는 방법을,
그 밖의 오류는 예외 이름과 내용을 적는다. 지표 worker_jobs_total의 reason 라벨로 둘을 나눠 센다.

리스(시나리오 S1 v2): 작업을 잡을 때 lease_until = 지금 + LEASE_SECONDS로 두고, 처리하는 동안 따로 연결한 스레드가
LEASE_SECONDS/3마다 연장한다. 워커나 노드가 죽어 연장이 멈추면 리스가 지나고, 다른 워커가 그 작업을 다시 잡는다.
MAX_ATTEMPTS번 잡혔는데도 끝나지 않은 작업은 failed로 끝낸다(영상 하나가 워커를 계속 죽이는 경우).
결과는 results/<작업 ID>/ 에 덮어쓰고, 마지막 기록은 지금 리스를 가진 워커만 한다(worker_id 조건).
v1(리스 없음)에서는 작업을 잡은 워커가 죽으면 그 작업이 running으로 영영 남았다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import signal
import socket
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import boto3
import cv2
import psycopg
from botocore.config import Config
from prometheus_client import Counter, Gauge, Histogram, start_http_server
from psycopg.types.json import Jsonb

import coach
import pipeline.run as P
import scoring

log = logging.getLogger('worker')

# 원본 커밋 + 과제용 변경 차수. 파이프라인 코드를 바꾸면 올린다(pipeline/SOURCE.md). 중간 산출물 재사용 키에 들어간다
PIPELINE_VERSION = os.environ.get('PIPELINE_VERSION', 'ski-ai-97d7bd7.infra1')
WORKER_ID = os.environ.get('WORKER_ID') or socket.gethostname()
POLL_SECONDS = float(os.environ.get('POLL_SECONDS', '2'))
MAX_VIDEO_SECONDS = float(os.environ.get('MAX_VIDEO_SECONDS', '60'))
LEASE_SECONDS = int(os.environ.get('LEASE_SECONDS', '120'))
MAX_ATTEMPTS = int(os.environ.get('MAX_ATTEMPTS', '3'))
FIGURES = ('inclination', 'form', 'tiles', 'roll', 'roll_check')

# reason: ok, 사용자 영상 문제(too_long·unreadable·no_skier·no_turns), 그 밖의 오류(error)
JOBS = Counter('worker_jobs_total', '끝낸 작업 수', ['result', 'reason'])
STAGE = Histogram('worker_stage_seconds', '단계별 처리 시간(초)', ['stage'],
                  buckets=(1, 2, 5, 10, 20, 30, 60, 120, 300, 600, 1200, 1800))
REUSE = Counter('worker_artifact_lookups_total', '중간 산출물(pose·roll) 재사용 조회', ['hit'])
BUSY = Gauge('worker_busy', '작업을 처리 중이면 1')
# 빠져도 리포트는 내는 부분(overlay: 결과 영상, score: 참고 점수, coach: 코치 한마디)을 만들지 못한 작업 수
PART_FAIL = Counter('worker_part_failures_total', '결과 영상·점수·코치를 만들지 못한 작업 수(리포트는 그대로 낸다)', ['part'])
for _part in ('overlay', 'score', 'coach'):
    PART_FAIL.labels(part=_part)  # 0도 보이게 미리 만든다
# 코치 LLM 토큰(학교 크레딧 원가 계산용). kind: input·output
LLM_TOKENS = Counter('worker_llm_tokens_total', '코치 LLM 토큰 수', ['kind'])
COACH = coach.from_env()  # (send, model) 또는 None(LLM_API_KEY 없음: 코치 끔)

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


# 대기 작업과, 리스가 지난 처리 중 작업(잡은 워커가 죽었다)을 접수 순서로 가져간다
CLAIM = """
UPDATE jobs SET status = 'running', worker_id = %(w)s, started_at = now(), attempts = attempts + 1,
       lease_until = now() + make_interval(secs => %(lease)s)
 WHERE id = (SELECT id FROM jobs
              WHERE (status = 'queued' OR (status = 'running' AND lease_until < now()))
                AND attempts < %(max)s
              ORDER BY submitted_at FOR UPDATE SKIP LOCKED LIMIT 1)
RETURNING id, video_key, attempts
"""
# MAX_ATTEMPTS번 잡혔는데 리스가 또 지난 작업은 끝낸다
GIVE_UP = """
UPDATE jobs SET status = 'failed', finished_at = now(), lease_until = NULL, error = %(msg)s
 WHERE status = 'running' AND lease_until < now() AND attempts >= %(max)s
RETURNING id
"""
RENEW = """
UPDATE jobs SET lease_until = now() + make_interval(secs => %(lease)s)
 WHERE id = %(id)s AND worker_id = %(w)s AND status = 'running'
"""
GIVE_UP_MSG = '분석이 여러 번 중간에 멈췄어요. 같은 영상을 다시 올리거나, 잠시 뒤에 다시 시도해 주세요.'


def claim(db: psycopg.Connection):
    with db.cursor() as cur:
        cur.execute(GIVE_UP, {'msg': GIVE_UP_MSG, 'max': MAX_ATTEMPTS})
        for (gid,) in cur.fetchall():
            log.warning('작업 포기(%s번 시도에도 끝나지 않음) %s', MAX_ATTEMPTS, gid)
            JOBS.labels('failed', 'gave_up').inc()
        cur.execute(CLAIM, {'w': WORKER_ID, 'lease': LEASE_SECONDS, 'max': MAX_ATTEMPTS})
        return cur.fetchone()


class Lease:
    """처리하는 동안 리스를 연장한다. 분석이 CPU를 오래 쓰므로 따로 연결한 스레드에서 한다."""

    def __init__(self, dsn: str, job_id):
        self.dsn, self.job_id = dsn, job_id
        self.lost = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name='lease', daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self):
        try:
            with psycopg.connect(self.dsn, autocommit=True) as db:
                while not self._stop.wait(LEASE_SECONDS / 3):
                    with db.cursor() as cur:
                        cur.execute(RENEW, {'lease': LEASE_SECONDS, 'id': self.job_id, 'w': WORKER_ID})
                        if cur.rowcount == 0:  # 다른 워커가 가져갔다(이 워커가 오래 멈췄던 경우)
                            self.lost = True
                            log.warning('리스를 잃었다 %s', self.job_id)
                            return
        except Exception:  # 연장을 못 하면 리스가 지나 다른 워커가 이어받는다. 처리는 계속한다
            log.exception('리스 연장 실패 %s', self.job_id)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


class UserError(Exception):
    """사용자가 영상을 바꿔서 고칠 수 있는 실패. 메시지가 화면에 그대로 보인다."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def check_video(path: Path) -> None:
    """분석 전에 영상을 열어 본다. 60초 넘는 영상 하나가 워커를 오래 붙잡지 않게 길이를 먼저 막는다."""
    cap = cv2.VideoCapture(str(path))
    try:
        fps, frames = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
        readable = cap.isOpened() and fps > 0 and frames > 0
    finally:
        cap.release()
    if not readable:
        raise UserError('unreadable', '영상을 열 수 없어요. 휴대폰으로 찍은 mp4 영상인지 확인해 주세요.')
    seconds = frames / fps
    if seconds > MAX_VIDEO_SECONDS + 0.5:
        raise UserError('too_long', f'영상이 {seconds:.0f}초예요. {MAX_VIDEO_SECONDS:.0f}초 이하로 잘라서 올려 주세요.')


def no_turns(out: Path) -> bool:
    """분석까지 했는데 턴이 하나도 없으면 그림 단계에서 실패한다. 이때는 영상 문제로 알린다."""
    p = out / 'analysis.json'
    try:
        return p.exists() and not json.loads(p.read_text()).get('turns')
    except ValueError:
        return False


def overlay_key(video_key: str) -> str:
    """결과 영상 키: videos/<작업 ID>.mp4 → videos/<작업 ID>.overlay.mp4. API(JobService.overlayKey)와 같은 규칙이다."""
    return video_key.removesuffix('.mp4') + '.overlay.mp4'


def make_overlay(video: Path, out: Path) -> Path | None:
    """pose.npz·series.npz·analysis.json으로 결과 영상을 그린다. 실패하면 None을 돌려주고 리포트만 낸다."""
    t0 = time.perf_counter()
    try:
        return P.R.render(str(video), out, log=log.info)
    except Exception:
        log.exception('결과 영상을 만들지 못했다(리포트는 낸다)')
        PART_FAIL.labels(part='overlay').inc()
        return None
    finally:
        _timings['render'] = time.perf_counter() - t0


def make_score(out: Path) -> Path | None:
    """analysis.json으로 참고 점수와 장면별 감점(score.json)을 만든다. 실패하면 None을 돌려주고 리포트만 낸다."""
    try:
        s = scoring.score(json.loads((out / 'analysis.json').read_text()))
        p = out / 'score.json'
        p.write_text(json.dumps(s, ensure_ascii=False))
        log.info('참고 점수 %s점, 감점 %d곳 (%s)', s['total'], len(s['deductions']), s['version'])
        return p
    except Exception:
        log.exception('점수를 만들지 못했다(리포트는 낸다)')
        PART_FAIL.labels(part='score').inc()
        return None


def make_coach(out: Path) -> Path | None:
    """score.json으로 코치 한마디(coach.json)를 만든다. 키가 없거나 실패하면 None을 돌려주고 리포트만 낸다."""
    if COACH is None or not (out / 'score.json').exists():
        return None
    send, model = COACH
    t0 = time.perf_counter()
    try:
        s = json.loads((out / 'score.json').read_text())
        a = json.loads((out / 'analysis.json').read_text())
        c = coach.coach(s, a, send, model)
        p = out / 'coach.json'
        p.write_text(json.dumps(c, ensure_ascii=False))
        for kind in ('input', 'output'):
            n = c['usage'].get(f'{kind}_tokens')
            if isinstance(n, int):
                LLM_TOKENS.labels(kind=kind).inc(n)
        log.info('코치 한마디 %s, 고칠 점 %d개, 토큰 %s', c['model'], len(c['focus']), c['usage'])
        return p
    except Exception as e:  # 네트워크·형식 오류. 키나 응답 본문이 로그에 남지 않게 예외 이름과 짧은 내용만 쓴다
        log.warning('코치 한마디를 만들지 못했다(리포트는 낸다): %s: %s', type(e).__name__, str(e)[:200])
        PART_FAIL.labels(part='coach').inc()
        return None
    finally:
        _timings['coach'] = time.perf_counter() - t0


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
        check_video(video)

        with db.cursor() as cur:
            cur.execute('SELECT pose_key, roll_key FROM artifacts WHERE video_sha256 = %s AND pipeline_version = %s',
                        (sha, PIPELINE_VERSION))
            hit = cur.fetchone()
        REUSE.labels(hit='true' if hit else 'false').inc()
        if hit:
            s3.download_file(bucket, hit[0], str(out / 'pose.npz'))
            if hit[1]:
                s3.download_file(bucket, hit[1], str(out / 'roll.npz'))

        try:
            P.run_one(str(video), SimpleNamespace(out=str(work), force=False, no_roll=False, cpu=True,
                                                  render=False, view='behind'))
        except P.T.NoSkierError as e:
            raise UserError('no_skier', '영상 앞부분에서 스키어를 찾지 못했어요. 스키어가 처음부터 화면에 보이도록 '
                                        '뒤에서 따라가며 찍은 영상을 올려 주세요.') from e
        except Exception as e:
            if no_turns(out):
                raise UserError('no_turns', '영상에서 턴을 찾지 못했어요. 턴이 4개 이상 들어가게 찍은 영상을 '
                                            '올려 주세요.') from e
            raise
        make_score(out)
        make_coach(out)
        overlay = make_overlay(video, out)

        t0 = time.perf_counter()
        prefix = f'results/{job_id}/'
        for name in ('analysis.json', 'score.json', 'coach.json', *(f'{n}.png' for n in FIGURES)):
            p = out / name
            if p.exists():
                ctype = 'application/json' if name.endswith('.json') else 'image/png'
                s3.upload_file(str(p), bucket, prefix + name, ExtraArgs={'ContentType': ctype})
        if overlay:
            s3.upload_file(str(overlay), bucket, overlay_key(video_key), ExtraArgs={'ContentType': 'video/mp4'})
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
            cur.execute("UPDATE jobs SET status = 'done', finished_at = now(), lease_until = NULL, video_sha256 = %s, "
                        'result_prefix = %s, pipeline_version = %s, stage_seconds = %s '
                        "WHERE id = %s AND worker_id = %s AND status = 'running'",
                        (sha, prefix, PIPELINE_VERSION, Jsonb(_rounded()), job_id, WORKER_ID))


def fail(db: psycopg.Connection, job_id, message: str) -> None:
    with db.cursor() as cur:
        cur.execute("UPDATE jobs SET status = 'failed', finished_at = now(), lease_until = NULL, error = %s, "
                    "stage_seconds = %s WHERE id = %s AND worker_id = %s AND status = 'running'",
                    (message[:500], Jsonb(_rounded()), job_id, WORKER_ID))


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
    dsn = os.environ['DATABASE_URL']
    with psycopg.connect(dsn, autocommit=True) as db:
        log.info('시작 worker_id=%s pipeline=%s coach=%s lease=%ss', WORKER_ID, PIPELINE_VERSION,
                 COACH[1] if COACH else '꺼짐(LLM_API_KEY 없음)', LEASE_SECONDS)
        while not _stop:
            job = claim(db)
            if job is None:
                time.sleep(POLL_SECONDS)
                continue
            job_id, video_key, attempts = job
            if attempts > 1:
                log.info('리스가 지난 작업을 이어받음(%s번째 시도) %s', attempts, job_id)
            _timings.clear()
            BUSY.set(1)
            t0 = time.perf_counter()
            try:
                with Lease(dsn, job_id):
                    process(db, s3, bucket, job_id, video_key)
                result, reason = 'done', 'ok'
            except UserError as e:
                log.info('작업 실패(영상 문제 %s) %s', e.reason, job_id)
                fail(db, job_id, str(e))
                result, reason = 'failed', e.reason
            except Exception as e:  # 한 작업이 실패해도 워커는 다음 작업으로 넘어간다
                log.exception('작업 실패 %s', job_id)
                fail(db, job_id, f'분석 중 오류가 났어요 ({type(e).__name__}: {e})')
                result, reason = 'failed', 'error'
            finally:
                BUSY.set(0)
            total = time.perf_counter() - t0
            JOBS.labels(result, reason).inc()
            for stage, sec in _timings.items():
                STAGE.labels(stage).observe(sec)
            STAGE.labels('total').observe(total)
            log.info(json.dumps({'job': str(job_id), 'result': result, 'reason': reason, 'total_s': round(total, 2),
                                 'stage_s': _rounded()}, ensure_ascii=False))


if __name__ == '__main__':
    main()
