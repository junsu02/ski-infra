# 장애 주입과 페일오버 (리포트 5.2, EVIDENCE 4.2)

`run.sh`가 화면과 같은 조회(초당 10건, k6 `tests/load/api.js`, 업로드 URL 발급 5% 포함)를 걸어 둔 채로 장애를 차례로 넣는다. 내 Solid Cloud 클러스터에만 쓴다.

- `2026-12-11-events.txt`: 사건 시각과 복구 시간
- `2026-12-11-watch.txt`: 2초마다 DB 주 서버·상태, api 준비 수, NotReady 노드
- `2026-12-11-timeline.csv`: 5초마다 성공(2xx)·실패 요청 수와 p95. 원시 k6 CSV는 URL에 조회 토큰이 있어 저장소에 넣지 않았다

## 2026-12-11 결과

조건: 앱 노드 3대(k3s 서버), api 2개, DB 2개(CloudNativePG, 비동기 복제), Traefik 2개. 지연은 Mac → VPN → 가상 라우터 LB를 지난 값이다.

| 장애 | 넣은 방법 | 탐지·전환 | 다시 정상 | 그 구간 요청 | 실패 |
|---|---|---|---|---|---|
| a. api 파드 1개 | `kubectl delete pod` | 바로(파드 종료 → 엔드포인트에서 빠짐) | 32초 뒤 api 2개 준비 | 1,498 | 0 (0%) |
| b. DB 주 서버 파드 | `kubectl delete pod ski-db-1` | 4초 만에 ski-db-2가 주 서버 | 11초 뒤 옛 주 서버가 복제로 다시 붙음 | 1,330 | 2 (0.15%, HTTP 500) |
| c. 앱 노드 1대(app-1, 새 주 서버·api 1개·Traefik 1개·CoreDNS가 있던 노드) | 그 노드에서 `k3s-killall.sh` | 46초 뒤 NotReady, 67초 뒤 DB 주 서버가 app-3의 ski-db-1로 | 노드를 되살린 뒤(3분 14초 뒤)에야 오류가 멈춤 | 423 | 288 (68%, HTTP 500·504, 30초 대기) |
| 앞뒤 정상 구간 | | | | 5,950 | 0 |

- a·b는 목표(접수 가용성 99.9%) 안이다. b의 실패 2건은 주 서버가 끊길 때 진행 중이던 쓰기다.
- c는 DB가 1분 만에 넘어갔는데도 API가 노드를 되살릴 때까지 거의 모든 요청을 실패했다.

## c의 근본 원인: CoreDNS가 1개뿐이었다

- api 로그: `java.net.UnknownHostException: ski-db-rw` 238건, `HikariPool-1 - Connection is not available, request timed out after 30000ms`. DB가 아니라 **이름 풀이(DNS)** 가 실패했다.
- k3s가 기본으로 깔아 주는 CoreDNS는 replicas 1이다. 그 파드가 app-1에 있었고, 노드가 NotReady여도 파드를 다른 노드로 옮기는 것은 5분(기본 tolerationSeconds 300) 뒤라 그동안 클러스터 안의 이름 풀이가 모두 멈췄다.
- 504는 죽은 노드의 api·Traefik으로 간 요청(엔드포인트에서 빠지기 전), 500은 살아 있는 api가 `ski-db-rw` 이름을 풀지 못한 것이다.
- SPEC의 SPOF 표에 CoreDNS가 없었다. k3s 기본 부품을 점검 대상에서 빠뜨렸다(ai-log 틀린 사례 26).
- 같은 원인으로 워커 파드가 DB 연결을 잃고 재시작했다(재시작 8~9회). 워커는 쿠버네티스가 다시 띄우므로 작업이 사라지지는 않지만, 처리 중이던 작업은 v1에서는 멈춘 채 남는다(S1).

## 개선

- 개선안: CoreDNS를 2개로 늘린다. k3s의 CoreDNS 매니페스트(`/var/lib/rancher/k3s/server/manifests/coredns.yaml`)에는 replicas가 없고 노드별로 흩어 두는 topologySpreadConstraints가 이미 있어서, `kubectl -n kube-system scale deploy coredns --replicas=2`로 다른 앱 노드에 하나 더 뜬다.
- **제출 시점(2026-12-11)에는 적용·재측정하지 못했다.** 리포트 5.2·10장에 남은 일로 적었다.
