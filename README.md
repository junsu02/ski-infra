# AI 스키 모의검정 리포트 서비스 — 인프라 설계 및 구축 최종 과제

스키 영상을 올리면 포즈 추정으로 턴 리듬·몸 기울기·전환 주춤을 재서 리포트를 주는 서비스를, Solid Cloud(Apache CloudStack) 위에 Terraform과 k3s로 구축하고 성능·가용성·비용을 측정한다. 서비스 이름은 미정이다.

- 우선순위: 1순위 성능·확장, 2순위 비용 효율
- 스펙: [`docs/SPEC.md`](docs/SPEC.md)
- 채점 근거 체크리스트: [`docs/EVIDENCE.md`](docs/EVIDENCE.md)
- 리포트: [`docs/REPORT.md`](docs/REPORT.md) (PDF는 `docs/REPORT.pdf`)
- AI 활용 기록: [`ai-log.md`](ai-log.md)

## 구성도

구축 후 채운다. 초안은 `docs/SPEC.md` 5장에 있다.

## 주요 수치

측정 후 채운다.

## 실행 방법

작성 예정.

## 폴더

| 폴더 | 내용 |
|---|---|
| `terraform/` | 인프라 코드, 정책(`policy/`) |
| `app/` | `api/`, `worker/` (분석 파이프라인은 본인 프로젝트 ski-ai에서 가져옴) |
| `config/` | k3s·Helm 값·매니페스트 |
| `tests/` | 부하 테스트(k6)와 측정 결과 |
| `scenarios/` | 시나리오별 타임라인·로그·포스트모템 |
| `evidence/` | 캡처 |
