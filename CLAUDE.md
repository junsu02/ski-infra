# CLAUDE.md — 인프라 설계 및 구축 최종 과제

이 저장소에서 일하는 AI 에이전트(Claude Code 등)가 따르는 작업 규칙이다. 무엇을 만드는지는 `docs/SPEC.md`, 채점 근거는 `docs/EVIDENCE.md`에 있다. 스펙이나 이 규칙을 벗어나야 하면 먼저 사람에게 묻는다.

## 한 줄 요약

스키 영상을 올리면 포즈 추정으로 턴 리듬·몸 기울기·전환 주춤을 재서 리포트를 주는 서비스를 Solid Cloud(Apache CloudStack) 위에 Terraform + k3s로 구축하고 성능·가용성·비용을 측정한다. API는 Spring Boot(Java), 워커는 Python이다. 분석 파이프라인은 본인 프로젝트 ski-ai에서 복사해 온다. 1순위 성능·확장, 2순위 비용 효율.

## 원본 ski-ai와의 관계

- 이 저장소는 원본 ski-ai(`~/Desktop/겨울창업/ski-ai`)와 분리한 과제용 프로젝트다. 원본은 읽기만 하고 수정·커밋하지 않는다.
- 파이프라인은 원본에 커밋된 버전을 `app/worker/pipeline/`에 복사한다. 원본 커밋 해시와 과제용으로 바꾼 점은 `app/worker/pipeline/SOURCE.md`에 적는다.
- 바꾼 점은 나중에 원본과 합칠 수 있게 작게 나눠 커밋한다. 합칠지는 과제를 마친 뒤 사람이 정한다.

## 절대 규칙

1. 실제 시크릿을 읽거나 출력하거나 커밋하지 않는다: API 키, 비밀번호, `*.tfvars`, `*.tfstate`, kubeconfig, `.env`, 키 파일. 값이 필요하면 사람이 환경 변수(`TF_VAR_*` 등)로 넣는다. 저장소에는 `terraform.tfvars.example`, `.env.example` 같은 예시만 둔다.
2. 인프라를 바꾸는 명령(`terraform apply`·`destroy`, `kubectl apply`·`delete`, `helm install`·`upgrade`·`uninstall`)은 사람이 plan·diff를 확인하고 승인한 뒤에만 실행한다. 자동 승인으로 실행하지 않는다.
3. 콘솔에서 자원을 만들지 않는다. 인프라 자원은 전부 Terraform으로 만든다. Provider가 지원하지 않는 자원만 예외이며, 그때는 자원 이름과 사유를 리포트에 적고 스크립트로 대신한다.
4. 사람이 찍힌 영상과 실제 개인정보는 저장소·리포트·캡처에 넣지 않는다. 테스트 영상은 저장소 밖에 두고, 기록에는 파일 이름 대신 길이·크기만 남긴다. 사람이 보이는 결과 영상(`overlay.mp4`)과 영상 장면이 들어간 결과 그림 `tiles.png`·`roll_check.png`도 캡처·커밋하지 않는다.
5. 부하·장애 시험은 내 Solid Cloud 환경에만 한다. 외부 서비스를 시험 대상으로 삼지 않는다.

## 통과 조건: "다 됐다"고 하기 전에 확인한다

- Terraform: `terraform fmt -check -recursive`, `terraform validate`, `tflint`, `checkov -d terraform`이 통과해야 한다. 조치하지 않은 항목은 사유를 `docs/REPORT.md` 4.3절에 남긴다.
- 정책: `terraform show -json` 결과에 `conftest test`가 통과해야 한다.
- 쿠버네티스(`config/k8s`): `scripts/k8s-check.sh`(kubeconform·kube-linter·trivy·checkov·conftest)가 통과해야 한다. 건너뛴 규칙은 이유를 `config/k8s/.checkov.yaml`과 `docs/REPORT.md` 4.3절에 남긴다. 실제 클러스터에 올리기 전 큰 변경은 로컬에 버리는 k3s를 띄워 확인한다(`config/k8s/README.md` 로컬 검증 기록).
- 앱: 테스트가 통과해야 한다(`cd app/api && ./gradlew test`, Docker 필요. 점수 규칙은 `python3 -m unittest discover -s app/worker/tests`). 배포용 컨테이너 이미지는 `linux/amd64`로 빌드한다(개발 PC가 Apple Silicon이다). compose를 다시 올릴 때마다 도는 단계(초기화 등)는 두 번 돌려 봐서 멱등인지 확인한다.
- 화면(`app/web`): 바꾸면 compose로 띄워 브라우저에서 업로드 → 진행 → 리포트(또는 실패 안내)까지 직접 확인하고, 콘솔에 오류(CSP 위반 포함)가 없어야 한다. 화면에서 올리는 시험 영상은 사람이 없는 합성 영상을 쓴다(고르면 미리보기가 뜬다). 실제 영상은 `scripts/e2e.sh`로 올린다. 실제 영상의 결과 화면은 맨 위 결과 영상에 사람이 보이므로 캡처하지 않고, 결과 영상은 `e2e.sh`의 범위 요청 응답과 브라우저 JS 값(재생 준비 상태·길이·크기)으로만 확인한다. 결과 화면의 모양은 결과 영상 자리에 합성 시험 패턴을 넣은 확인용 작업으로 보고, 끝나면 그 작업을 지운다. '영상 장면 보기'(`tiles`·`roll_check`)는 열지 않는다. 웹을 다시 빌드한 뒤에는 페이지를 새로고침하고 확인한다(주소의 `#` 뒤만 바꾸면 예전 `app.js`가 그대로 돈다).
- 커밋 전: `gitleaks git --pre-commit --staged`(스테이징된 변경)와 커밋 뒤 `gitleaks git`(이력) 결과가 0건이어야 한다. 작업 폴더 전체(`gitleaks dir`)는 git이 무시하는 로컬 `.env`까지 잡으므로 기준으로 쓰지 않는다.

## 기록 규칙

- 수치를 낼 때는 원시 결과(k6 요약 JSON, 쿼리 결과, 로그)를 `tests/`나 `scenarios/`에 남기고, 측정 조건(일시·도구·반복 횟수·영상 길이)을 함께 적는다.
- 캡처는 `evidence/<항목번호>-<내용>.png`로 저장한다(예: `evidence/4.1-k6-baseline.png`). IP·계정·키는 가린다.
- 시나리오는 `scenarios/S<번호>/`에 분 단위 타임라인·로그·전후 수치·포스트모템을 둔다.
- AI가 틀린 것을 발견하면 바로 `ai-log.md`의 "AI가 틀린 사례"에 적는다: 맡긴 일 / 틀린 내용 / 알아챈 방법 / 고친 방법.

## 환경 메모

- Solid Cloud는 Apache CloudStack(`https://dku.kloud.zone`)이다. Terraform provider는 W9 실습과 같은 `cloudstack/cloudstack ~> 0.5.0`을 쓴다. 배포와 접속은 OpenVPN에 연결한 상태에서만 된다.
- 기존 네트워크(Shared Network 등)를 쓸 때는 이름으로 조회하는 data source가 없어서 ID를 변수로 받는다(W9).
- 운영 서버에는 CoreML이 없으므로 파이프라인은 항상 CPU(FP32) 경로(`--cpu`)로 돌린다.
- 저장소는 본인 GitHub의 비공개 저장소다. 공개로 바꿀지는 사람이 정한다(`docs/SPEC.md` 9장).
- 도구 설치: tflint는 Homebrew 기본 저장소에 없어 공식 tap으로 설치한다(`brew install --cask terraform-linters/tap/tflint`). checkov는 Homebrew 설치가 gcc 의존성(Xcode Command Line Tools 필요)에서 실패해서 공식 Docker 이미지(`bridgecrew/checkov`)로 실행한다.
- 제출 파일은 `학번_이름_최종과제.zip`이다. `.terraform/`, state, 실제 tfvars, `.env`, 키, 영상은 넣지 않는다.
