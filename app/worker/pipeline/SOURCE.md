# 파이프라인 출처

| 항목 | 내용 |
|---|---|
| 원본 | 본인 프로젝트 ski-ai (`~/Desktop/겨울창업/ski-ai`) |
| 커밋 | `97d7bd7cdf9be4c23b610d39e626a74c55622c0b` (2026-11-27) |
| 가져온 방법 | `git archive 97d7bd7 pipeline` — git이 추적하는 파일 8개를 그대로 |
| 라이선스 | 본인 코드. 의존 라이브러리는 BSD·MIT·Apache-2.0 계열 (`THIRD_PARTY.md`) |

## 과제용으로 바꾼 코드

아직 없다. 바꾸면 아래 표에 적고, 원본과 합치기 쉽게 따로 커밋한다.

| 날짜 | 파일 | 바꾼 점 | 이유 |
|---|---|---|---|

## 고칠 후보 (아직 안 고침)

- 사람이 없는 영상: 스키어를 놓치면 프레임마다 3조각 재검출을 해서 3초 영상에도 포즈 단계가 170초 걸렸고(amd64 에뮬레이션, 2 CPU), 마지막에 그림 단계에서 `Number of columns must be a positive integer, not 0`로 실패했다. 앞부분에서 스키어를 못 찾으면 '스키어 없음'으로 일찍 끝내는 것이 비용과 오류 문구 모두에 낫다. 측정: `tests/baseline/README.md`

## 원본과 다르게 쓰는 점 (코드 밖)

- `opencv-python` 대신 같은 버전의 `opencv-python-headless`를 쓴다. 서버 컨테이너에는 화면이 없어 GUI 라이브러리가 필요 없다. rtmlib은 GUI용 OpenCV를 의존성으로 걸어 둬서 `--no-deps`로 따로 설치한다(`../requirements-nodeps.txt`).
- 워커(`../worker.py`)가 `run_one`을 CPU(FP32)로 부른다. 단계별 시간을 재려고 `track`·`estimate`·`analyze`·그림 함수를 감싸지만 파이프라인 파일은 그대로다.
- `render.py`(`overlay.mp4`)는 MVP에서 쓰지 않는다. `run.py`가 불러오므로 파일은 남긴다.
