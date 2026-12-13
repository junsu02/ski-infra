# 채점 근거 체크리스트

안내서 6장 기준이다. 세부 항목은 충족(배점 전부)·부분 충족(절반)·미충족(0점) 세 단계로 채점되고, **측정값·캡처·코드 같은 근거 없이 설명만 있으면 미충족**이다. 항목마다 무엇으로 증명할지 정해 두고, 근거를 채우면 `[x]`로 바꾼다.

캡처 이름: `evidence/<항목번호>-<내용>.png` (예: `evidence/4.1-k6-baseline.png`). IP·계정·키는 가린다.

## ① 기획·요구사항 (8)

- [x] 1.1 문제와 사용자 (2): 고객 정의, 검정 준비생·강사가 겪는 문제 → REPORT 1.1
- [x] 1.2 우선순위와 수치 목표 (3): 1순위 성능·확장, 2순위 비용 효율, 양보한 것, SLI·목표 표 → REPORT 1.2·1.3
- [x] 1.3 규모 가정과 산정 근거 (3): 시즌 건수 → 피크 시간당 건수 → 필요한 워커 수 계산 → REPORT 1.4

## ② 인프라 설계 (20)

- [x] 2.1 도식과 구현의 일치 (4): 구성도 이름 = Terraform·매니페스트 리소스 이름, 요청·배포·시나리오 흐름도 → REPORT 2.1·3장
- [x] 2.2 이중화와 SPOF 제거 (5): SPOF 표(멈추면·대책·남는 위험), api 2개, DB 주·복제, 노드 분산 → REPORT 2.3
- [x] 2.3 부하 분산·확장·캐시 (5): LB·HPA·KEDA 워커 확장 기록, 캐시 히트율(상태 조회·중간 산출물·같은 영상) → REPORT 2.4(조회 캐시는 부하 시험 근거로 두지 않음)
- [x] 2.4 네트워크와 접근 경로 분리 (3): 사용자·관리·데이터 경로 그림, 방화벽·NetworkPolicy 규칙 → REPORT 2.5
- [x] 2.5 대안 비교와 트레이드오프 (3): 결정 표, 속도·원가 vs 정확도 측정 → 경량 모드는 범위에서 뺌(SPEC 9장 2026-12-11). 플랫폼·CPU 수별 처리 시간과 원가로 비교하고, 정확도는 플랫폼 차이(틀린 사례 9)로 다룬다

## ③ 구축·재현성 (12)

- [x] 3.1 서비스 동작 (4): 업로드 → 리포트 시연 영상·캡처 → REPORT 4.5, `evidence/3.1-*.png` 6장(시연 영상은 없음)
- [x] 3.2 Terraform 배포와 destroy 후 재생성 (5): destroy → apply 터미널 기록, 걸린 시간, 재생성 후 동작 확인 → REPORT 4.2(destroy → apply 1분 12초, 노드 5대 Ready, S2 `worker_count` 변경). 앱까지 설치된 클러스터 전체를 다시 만드는 시간은 못 잼
- [x] 3.3 fmt·validate 통과와 변수 분리 (3): 실행 캡처, `variables.tf`·`outputs.tf`·`terraform.tfvars.example` → REPORT 4.1, `evidence/3.3-terraform-checks.png`

## ④ 검증·수치 (15)

- [x] 4.1 부하 테스트와 병목 분석 (5): k6 결과, 단계별 처리 시간, 개선 전후 비교 → REPORT 5.1, `tests/load/`
- [x] 4.2 장애 주입과 페일오버 측정 (4): api 파드·노드·DB 주 서버 장애 때 오류율과 전환 시간 → REPORT 5.2, `tests/failover/`, `evidence/4.2-failover-node-c.png`
- [x] 4.3 SLI·SLO 정의와 달성 여부 (3): Grafana 대시보드, 측정 기간의 달성률 → REPORT 5.3, `evidence/4.3-grafana-dashboard.png`(30일 달성률 대신 측정 구간별 판정과 오류 예산 계산)
- [x] 4.4 백업·복구와 RPO·RTO 측정 (3): 백업 → 소실 → 복원, 실측 RPO·RTO → REPORT 5.4, `tests/backup/`

## ⑤ 보안·DevSecOps (10)

- [x] 5.1 접근 제어·최소 권한·네트워크 분리 (3): 방화벽, NetworkPolicy, 비공개 저장소, 만료 URL, 서비스 계정 권한 → REPORT 6.1·2.5
- [x] 5.2 Terraform 정적 분석과 조치 (3): tflint·checkov 결과 캡처, 조치·미조치 사유 표 → REPORT 4.3
- [x] 5.3 Policy as Code 또는 파이프라인 (2): conftest 규칙 2개 이상, 일부러 어긴 코드가 걸리는 캡처 → REPORT 4.4, `evidence/5.3-policy-blocks-bad-plan.png`
- [x] 5.4 시크릿 관리와 라이선스 정리 (2): 시크릿 주입 방식, gitleaks 결과, `THIRD_PARTY.md` → REPORT 6.2·6.4, `evidence/5.4-gitleaks-history.png`

## ⑥ AI 활용 (8)

- [x] 6.1 활용 범위와 방법, 사전 설계·지침 (2): `docs/SPEC.md`, `CLAUDE.md`, 통과 조건 → REPORT 8.1~8.3
- [x] 6.2 AI 결과를 확인한 방법 (3): validate·plan·정적 분석·테스트·실측으로 확인한 기록 → REPORT 8.4
- [x] 6.3 AI가 틀린 사례 2건 이상 (3): `ai-log.md` → REPORT 8.5

## ⑦ 창의·상용화 (7)

- [x] 7.1 문제 선택과 차별점 (2): 포즈 추정 기반 모의검정, CPU가 무거운 비동기 파이프라인 → REPORT 9.2
- [x] 7.2 비용 구조 (3): 월 비용(시즌·비시즌), 리포트 1건 원가(워커 vCPU·분 × 단가 + 저장), 사용자당 비용 → REPORT 9.1
- [x] 7.3 규모가 커질 때 바뀌는 점과 위험 (2): GPU 워커, 상용 객체 스토리지(국내 리전), 영상 개인정보 규제 → REPORT 9.3

## ⑧ 시나리오 대응 (20) — S1 장애 + S2 성장

REPORT 7장, `scenarios/S1/`·`scenarios/S2/`.

- [x] 8.1 상황 설정과 대응 목표 (4)
- [x] 8.2 재현과 대응 증거: 분 단위 타임라인·로그·캡처 (6)
- [x] 8.3 개선 설계와 전후 수치 비교, Terraform 변경 포함 (6)
- [x] 8.4 포스트모템: 근본 원인과 재발 방지 (4)

## 감점·가산

- [x] 인프라 자원 전부 Terraform으로 생성 (아니면 ③ 12점 전체 0점)
- [x] 시크릿 실제 값 0건: 제출 파일·리포트·캡처·공개 저장소 커밋 이력 (있으면 −10점) → gitleaks 이력 0건(REPORT 6.2)
- [x] 오픈소스 이름·버전·라이선스·출처 정리 (위반·미표기 −5점) → `THIRD_PARTY.md`
- [ ] 마감 전 제출 (지각은 총점 20% 감점, 마감 당일 23:59 이후 제출 불가)
- [x] (선택) 제출 내용과 같은 공개 GitHub 주소를 README에 (+2점) → README 맨 위, REPORT 표지
