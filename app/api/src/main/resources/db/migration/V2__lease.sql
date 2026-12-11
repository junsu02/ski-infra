-- 시나리오 S1 v2: 작업 리스. 워커가 작업을 잡으면 lease_until을 두고 처리하는 동안 연장한다.
-- 연장이 멈추면(워커·노드 장애) 리스가 지나고 다른 워커가 다시 잡는다(app/worker/worker.py).
ALTER TABLE jobs ADD COLUMN lease_until timestamptz;

-- v1 워커가 잡고 있던 작업은 리스가 없다. 바로 다시 잡을 수 있게 한다(결과는 작업 ID 기준으로 덮어쓰므로 두 번 돌아도 같다).
UPDATE jobs SET lease_until = now() WHERE status = 'running';

CREATE INDEX jobs_lease_idx ON jobs (lease_until) WHERE status = 'running';
