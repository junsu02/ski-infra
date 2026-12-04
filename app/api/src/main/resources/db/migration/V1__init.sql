-- 작업 테이블이 곧 대기열이다. 워커는 status = 'queued'인 행을 FOR UPDATE SKIP LOCKED로 가져간다.
-- v1에는 리스(lease_until)가 없다. 시나리오 S1에서 V2 마이그레이션으로 더한다.
CREATE TABLE jobs (
    id               uuid        PRIMARY KEY,
    token_hash       text        NOT NULL, -- 조회 토큰의 SHA-256. 토큰 자체는 저장하지 않는다
    status           text        NOT NULL CHECK (status IN ('uploading', 'queued', 'running', 'done', 'failed')),
    video_key        text        NOT NULL,
    size_bytes       bigint      NOT NULL CHECK (size_bytes > 0),
    video_sha256     text,
    attempts         int         NOT NULL DEFAULT 0,
    worker_id        text,
    created_at       timestamptz NOT NULL DEFAULT now(), -- 업로드 URL 발급
    submitted_at     timestamptz,                        -- 업로드 완료·접수 (리포트 시간 SLI의 시작)
    started_at       timestamptz,
    finished_at      timestamptz,
    error            text,
    result_prefix    text,
    pipeline_version text,
    stage_seconds    jsonb                               -- 단계별 처리 시간(초)
);

CREATE INDEX jobs_queue_idx ON jobs (submitted_at) WHERE status = 'queued';
CREATE INDEX jobs_active_idx ON jobs (status) WHERE status IN ('uploading', 'queued', 'running');

-- 같은 영상(SHA-256)의 중간 산출물. 있으면 워커가 포즈 추정을 건너뛴다.
CREATE TABLE artifacts (
    video_sha256     text        NOT NULL,
    pipeline_version text        NOT NULL,
    pose_key         text        NOT NULL,
    roll_key         text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (video_sha256, pipeline_version)
);
