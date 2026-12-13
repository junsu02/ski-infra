# AI 스키 모의검정 리포트 서비스 — 인프라 설계 및 구축 최종 과제

스키 영상을 올리면 포즈 추정으로 턴 리듬·몸 기울기·전환 주춤을 재서 리포트를 주는 서비스를, Solid Cloud(Apache CloudStack) 위에 Terraform과 k3s로 구축하고 성능·가용성·비용을 측정한다. 서비스 이름은 미정이다.

원본 프로젝트 ski-ai와 분리한 과제용 저장소다. 분석 파이프라인은 원본 커밋을 복사해 왔고 출처는 [`app/worker/pipeline/SOURCE.md`](app/worker/pipeline/SOURCE.md)에 있다.

- GitHub 공개 저장소: https://github.com/junsu02/ski-infra (제출 zip과 같은 내용)
- 우선순위: 1순위 성능·확장, 2순위 비용 효율
- 스펙: [`docs/SPEC.md`](docs/SPEC.md)
- 채점 근거 체크리스트: [`docs/EVIDENCE.md`](docs/EVIDENCE.md)
- 리포트: [`docs/REPORT.md`](docs/REPORT.md) (PDF는 `docs/REPORT.pdf`)
- AI 활용 기록: [`ai-log.md`](ai-log.md)
- 오픈소스 목록: [`THIRD_PARTY.md`](THIRD_PARTY.md)

## 구성도

C4 모델로 세 장을 그렸다. 1·2장은 무엇이 무엇과 통신하는지, 3장은 그것이 Solid Cloud 어디에 놓이는지 보여 준다. 실제로 구축한 구성 그대로이며 리포트 2.1절과 같은 그림이다. 그림은 코드로 그린다([`docs/architecture/`](docs/architecture/README.md)).

**1. 시스템 맥락**: 누가 쓰고 무엇에 기대나

![시스템 맥락](docs/architecture/1-context.png)

**2. 컨테이너**: 서비스 안에서 따로 도는 것들

![컨테이너](docs/architecture/2-container.png)

**3. 배포**: Solid Cloud 위 k3s

![배포](docs/architecture/3-deployment.png)

## 주요 수치

2026-12-09~11, Solid Cloud(앱 노드 3대 + 워커 노드 2~3대, 각 2 vCPU·4GB)에서 쟀다. 측정 조건과 원시 결과는 리포트 5·7·9장과 `tests/`·`scenarios/`에 있다.

| 항목 | 목표 | 결과 |
|---|---|---|
| 리포트 시간 평시 p95 | 5분 | 1.7~1.9분(10초 클립 1건씩) |
| 리포트 시간 피크 p95 | 15분 | 15.0분 → **9.5분**(S2, 워커 노드 3대 + KEDA) |
| 피크 처리량 | 시간당 90건 | 69건 → **100건**(S2) |
| 접수 API p95 | 300ms | 약 100ms(k6 단계별 부하, 28,837건 실패 0) |
| 노드 1대 장애 때 작업 유실 | 0건 | 1건 → **0건**(S1, 작업 리스) |
| 노드 1대 장애 때 접수 실패율 | — | 44% → **8%**(CoreDNS 1개 → 2개) |
| DB 복구 RPO / RTO | 1분 / 15분 | 61초 / 47초 |
| 같은 영상 다시 분석 | — | 333초 → **6초**(포즈 결과 재사용) |
| 월 비용(상용 단가로 환산) | — | 시즌 약 225달러, 비시즌 약 112달러, 리포트 1건 약 42원 |

## 실행 방법

### 로컬 (docker compose)

화면(nginx)·API(Spring Boot)·워커(Python)·PostgreSQL·SeaweedFS(S3 호환)를 한 번에 띄운다. 이미지는 운영과 같은 linux/amd64가 기본이다.

```bash
scripts/dev-env.sh                 # 처음 한 번: .env를 무작위 값으로 만든다(커밋 안 함)
docker compose up -d --build --wait
open http://localhost:8080         # 화면에서 영상을 올리고 진행 상황, 결과 영상·참고 점수·장면별 감점과 리포트를 본다
scripts/e2e.sh <영상.mp4>          # 또는 명령줄로: 업로드 → 접수 → 분석 → 리포트·결과 영상·참고 점수, 걸린 시간과 결과 화면 링크 출력
docker compose stop                # 멈추기 (데이터까지 지우려면 docker compose down -v)
```

- 화면·입구: `http://localhost:8080`. 이 주소 하나가 `/api/`는 API로, `/ski/`는 객체 저장소로 넘긴다(만료 URL 업로드·그림·결과 영상). 결과 링크는 `#/jobs/<작업 ID>/<토큰>` 모양이고, 그 브라우저의 "올린 영상" 목록에 남는다.
- Mac(Apple Silicon)에서 시연할 때는 `PLATFORM=linux/arm64 WORKER_CPUS=4 docker compose up -d --build --wait`로 띄우면 10초 클립이 약 2분 걸린다(기본값 amd64·CPU 2에서는 약 5.5분, `tests/baseline/README.md`). 처리 시간 기준선은 운영과 같은 amd64·CPU 2로 잰다.
- 확인용 포트: API `http://localhost:8081` (`/readyz`, `/actuator/prometheus`), 워커 지표 `http://localhost:9100/metrics`, PostgreSQL 5432. 객체 저장소는 호스트에 따로 열지 않는다.
- 영상은 저장소 밖에 둔다. 본인이 찍혔고 얼굴이 식별되지 않는 클립만 쓴다. 결과 화면(관절·몸 기울기를 그린 결과 영상 포함)은 저장소 주인 본인 영상일 때만 캡처하고, 알아볼 수 있는 다른 사람이 보이면 가린다(`CLAUDE.md` 규칙 4). 원본과 결과 영상은 30일 뒤 지워진다.
- API 테스트: `cd app/api && ./gradlew test` (Docker 필요, Testcontainers로 PostgreSQL을 띄운다)
- 점수 규칙 테스트: `python3 -m unittest discover -s app/worker/tests` (외부 라이브러리 없음). 참고 점수의 기준값은 임시이고 검정 점수가 아니다. 기준은 `app/worker/scoring.py` 위쪽 상수에 모여 있다.

### 클러스터 (Solid Cloud)

1. 인프라: `terraform/README.md` (네트워크·가상 라우터·k3s 노드 5대, apply는 사람이)
2. 이미지: git 태그(`v0.1.0`)를 push하면 GitHub Actions가 테스트 → amd64 빌드 → trivy 검사 → GHCR에 올린다(`.github/workflows/images.yml`)
3. 배포: `config/k8s/README.md`의 설치 순서(오퍼레이터 → 시크릿 → DB·앱 → SeaweedFS → 버킷). 적용 전 `scripts/k8s-check.sh`로 매니페스트를 검사한다

```bash
INSECURE=1 scripts/e2e.sh <영상.mp4> https://<서비스 주소>   # 자체 서명 인증서라 검증을 끈다
```

## 폴더

| 폴더 | 내용 |
|---|---|
| `terraform/` | 인프라 코드, 정책(`policy/`) |
| `app/` | `web/`(화면, 정적 HTML·JS + nginx 입구), `api/`(Spring Boot), `worker/`(Python, 분석 파이프라인은 ski-ai에서 복사) |
| `config/` | `k8s/`(클러스터 매니페스트·Helm 값·정책, 설치 순서), `local/`(compose용 SeaweedFS 스크립트) |
| `scripts/` | `dev-env.sh`(로컬 .env), `e2e.sh`(한 건 처리 시간 측정), `detect-path-stats.py`(작업별 검출 경로·재검색 횟수), `tf-check.sh`·`k8s-check.sh`(배포 전 정적 검사), `k8s-secrets.sh`(클러스터 시크릿 만들기, 사람이 실행) |
| `.github/workflows/` | 이미지 빌드·검사·업로드 |
| `tests/` | 부하 테스트(k6)와 측정 결과 |
| `scenarios/` | 시나리오별 타임라인·로그·포스트모템 |
| `evidence/` | 캡처 |
