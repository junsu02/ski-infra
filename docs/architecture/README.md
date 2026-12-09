# 구성도

C4 모델(https://c4model.com)에 따라 확대 단계별로 세 장을 그린다. 한 장에는 한 가지 수준만 담는다.

| 그림 | 보여 주는 것 |
|---|---|
| `1-context.png` 시스템 맥락 | 누가 서비스를 쓰고, 서비스가 바깥의 무엇에 기대는지 |
| `2-container.png` 컨테이너 | 서비스 안에서 따로 도는 프로그램(도커 이미지)과 저장소, 그 사이의 통신 |
| `3-deployment.png` 배포 | 위 컨테이너가 Solid Cloud 네트워크·k3s 노드 어디에 놓이는지 |

## 표기

- 상자마다 이름, `[종류: 기술]`, 하는 일을 적는다.
- 화살표는 요청을 시작하는 쪽에서 나가고, 무엇을 하는지와 `[프로토콜]`을 적는다.
- 아직 코드에 없는 것은 점선으로 그린다(지금은 Valkey).
- 3장은 쿠버네티스·오픈소스 아이콘을 쓴다. 아이콘이 없는 것은 비슷한 쿠버네티스 아이콘으로 대신했다(SeaweedFS → 저장소, KEDA → HPA, Valkey → StatefulSet).

## 다시 그리기

```bash
brew install graphviz
python3 -m venv .venv && .venv/bin/pip install -r docs/architecture/requirements.txt
.venv/bin/python docs/architecture/draw.py
```

- 저장소 루트에서 실행한다. `.venv/`는 git이 무시한다.
- 한글 글꼴은 macOS의 Apple SD Gothic Neo다. 다른 OS에서는 `draw.py`의 `FONT`를 바꾼다.
- 배치는 Graphviz가 정한다. 칸 순서를 잡으려고 보이지 않는 선과 `ordering=out`을 조금 썼다(코드 주석 참고).

## 구현과 맞추기

채점 항목 2.1(도식과 구현의 일치)에 따라, 구축하면서 그림 속 이름을 Terraform·매니페스트의 리소스 이름으로 바꾸고 그림을 다시 뽑는다. 노드 수(앱 3, 워커 2~N)와 포트(들어옴 443, 관리 포트는 VPN 대역만)도 Terraform 값과 같게 유지한다.
