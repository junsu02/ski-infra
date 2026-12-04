# AI 스키 모의검정 리포트 서비스 — 인프라 설계 및 구축 최종 과제

스키 영상을 올리면 포즈 추정으로 턴 리듬·몸 기울기·전환 주춤을 재서 리포트를 주는 서비스를, Solid Cloud(Apache CloudStack) 위에 Terraform과 k3s로 구축하고 성능·가용성·비용을 측정한다. 서비스 이름은 미정이다.

원본 프로젝트 ski-ai와 분리한 과제용 저장소다. 분석 파이프라인은 원본 커밋을 복사해 왔고 출처는 [`app/worker/pipeline/SOURCE.md`](app/worker/pipeline/SOURCE.md)에 있다.

- 우선순위: 1순위 성능·확장, 2순위 비용 효율
- 스펙: [`docs/SPEC.md`](docs/SPEC.md)
- 채점 근거 체크리스트: [`docs/EVIDENCE.md`](docs/EVIDENCE.md)
- 리포트: [`docs/REPORT.md`](docs/REPORT.md) (PDF는 `docs/REPORT.pdf`)
- AI 활용 기록: [`ai-log.md`](ai-log.md)
- 오픈소스 목록: [`THIRD_PARTY.md`](THIRD_PARTY.md)

## 구성도

구축 후 채운다. 초안은 `docs/SPEC.md` 5장에 있다.

## 주요 수치

측정 후 채운다.

## 실행 방법

### 로컬 (docker compose)

API(Spring Boot)·워커(Python)·PostgreSQL·SeaweedFS(S3 호환)를 한 번에 띄운다. 이미지는 운영과 같은 linux/amd64가 기본이다.

```bash
scripts/dev-env.sh                 # 처음 한 번: .env를 무작위 값으로 만든다(커밋 안 함)
docker compose up -d --build --wait
scripts/e2e.sh <영상.mp4>          # 업로드 → 접수 → 분석 → 리포트, 걸린 시간 출력
```

- API: `http://localhost:8080` (`/readyz`, `/actuator/prometheus`), 워커 지표: `http://localhost:9100/metrics`
- 영상은 저장소 밖에 둔다. 본인이 찍혔고 얼굴이 식별되지 않는 클립만 쓴다.
- API 테스트: `cd app/api && ./gradlew test` (Docker 필요, Testcontainers로 PostgreSQL을 띄운다)

### 클러스터 (Solid Cloud)

작성 예정 (D2~D3).

## 폴더

| 폴더 | 내용 |
|---|---|
| `terraform/` | 인프라 코드, 정책(`policy/`) |
| `app/` | `api/`(Spring Boot), `worker/`(Python, 분석 파이프라인은 ski-ai에서 복사) |
| `config/` | k3s·Helm 값·매니페스트, `local/`(compose용 SeaweedFS 스크립트) |
| `scripts/` | `dev-env.sh`(로컬 .env), `e2e.sh`(한 건 처리 시간 측정), `detect-path-stats.py`(작업별 검출 경로·재검색 횟수) |
| `tests/` | 부하 테스트(k6)와 측정 결과 |
| `scenarios/` | 시나리오별 타임라인·로그·포스트모템 |
| `evidence/` | 캡처 |
