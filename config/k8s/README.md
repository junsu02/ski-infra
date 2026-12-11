# 쿠버네티스 배포 (`config/k8s`)

Terraform이 만든 k3s 클러스터(앱 노드 3 + 워커 노드 2) 위에 서비스를 올린다. 구성의 이유는 `docs/SPEC.md` 5장(구성·SPOF)과 7장(보안)에 있다.

## 무엇이 어디에 도는가

| 구성 요소 | 방식 | 개수 | 노드 | 정의 |
|---|---|---|---|---|
| 입구 | k3s 내장 Traefik, 443에서 TLS 종료, `/api/`·`/ski/`·`/` 경로 분배, `/api/` 요청 수 제한 | 2(k3s 기본 1) | 앱(노드마다 1) | `system/traefik-config.yaml`, `base/ingress.yaml` |
| 화면 | nginx (정적 파일) | 3 | 앱(노드마다 1) | `base/web.yaml` |
| API | Spring Boot, HPA(CPU 70%) | 2~4 | 앱 | `base/api.yaml` |
| 워커 | Python 분석 파이프라인 | 2 고정(v1) / KEDA 0~2(S2 v2) | 워커(노드마다 1) | `base/worker.yaml`, `keda/` |
| DB | CloudNativePG 주·복제, 작업 테이블 = 대기열 | 2 | 앱(서로 다른 노드) | `base/db.yaml` |
| 객체 저장소 | SeaweedFS: master 3(raft), volume 3(2벌 복제 001), filer 2(+S3 게이트웨이, 메타데이터는 DB) | 8 | 앱 | `helm/seaweedfs-values.yaml` |
| 오퍼레이터 | CloudNativePG(`cnpg-system`), KEDA(`keda`) | 각 1 | 앱 | `helm/*-values.yaml` |

- 네임스페이스 `ski`는 Pod Security `restricted`로 집행한다: 모든 파드가 비루트(UID 10000 이상)·권한 상승 없음·capabilities 전부 버림·seccomp. web·api·worker·SeaweedFS는 루트 파일 시스템도 읽기 전용이다.
- NetworkPolicy: 기본 차단에 필요한 길만 연다(`base/networkpolicy.yaml` 맨 위 그림). 워커만 학교 LLM(443)으로 나갈 수 있다.
- 시크릿은 저장소에 없다. DB 계정은 CloudNativePG가, S3 키는 `scripts/k8s-secrets.sh`가 클러스터 안에서 만든다. 학교 LLM 키와 GHCR 토큰은 사람이 환경 변수로 넣는다.
- 버전 고정: 차트 CloudNativePG 0.30.0(오퍼레이터 1.31.0), KEDA 2.21.1, SeaweedFS 4.56.0. PostgreSQL 이미지 18.7. 우리 이미지는 git 태그(`v0.1.0` → `0.1.0`)로 CI가 만든다.

## 폴더

| 경로 | 내용 |
|---|---|
| `base/` | kustomize: 네임스페이스, DB, api·web·worker, ingress, NetworkPolicy, PDB, HPA |
| `keda/` | 워커 확장 규칙(ScaledObject). 시나리오 S2의 전·후를 나눠 재려고 따로 둔다 |
| `jobs/storage-init.yaml` | 버킷 `ski`와 `videos/` 30일 보존(로컬 `config/local/seaweedfs-init.sh`와 같은 일) |
| `helm/` | 차트 값: CloudNativePG·KEDA 오퍼레이터, SeaweedFS, kube-prometheus-stack(관측) |
| `system/traefik-config.yaml` | k3s 내장 Traefik 설정 덧씌우기(2개·PDB·앱 노드) |
| `monitoring/` | 관측: 네임스페이스, PodMonitor(api·worker·DB·Traefik), 알림 규칙(SLO 기준), Grafana 대시보드 |
| `policy/` | conftest 정책(Policy as Code)과 단위 시험 |
| `.kube-linter.yaml`, `.checkov.yaml` | 정적 분석 설정. 건너뛰는 규칙은 이유와 함께 |

## 배포 전 검사 (클러스터에 접속하지 않는다)

```bash
scripts/k8s-check.sh
```

kustomize·Helm 렌더링(`system/`·`jobs/` 포함) → kubeconform(쿠버네티스 스키마와 고정한 차트의 CRD) → kube-linter → trivy config → checkov → conftest(정책 단위 시험 15개 + 렌더링 결과 검사). Docker가 필요하다(kubeconform·kube-linter·checkov 이미지).

## 설치 순서 (사람이 실행)

클러스터를 바꾸는 명령은 사람이 바뀔 내용을 보고 실행한다(CLAUDE.md 절대 규칙 2). VPN에 연결하고 kubeconfig를 정한다.

```bash
export KUBECONFIG=~/.kube/ski-infra.yaml
```

1. 이미지: 커밋을 push하고 git 태그 `v0.1.0`을 push하면 GitHub Actions(`.github/workflows/images.yml`)가 테스트 → amd64 빌드 → trivy 검사 → GHCR 업로드를 한다. 저장소가 비공개면 GHCR 패키지도 비공개라 5단계에서 pull secret을 만든다.
2. 차트 저장소

   ```bash
   helm repo add cnpg https://cloudnative-pg.github.io/charts
   helm repo add kedacore https://kedacore.github.io/charts
   helm repo add seaweedfs https://seaweedfs.github.io/seaweedfs/helm
   helm repo update
   ```

3. 오퍼레이터 (CRD를 함께 설치한다)

   ```bash
   helm upgrade --install cnpg cnpg/cloudnative-pg --version 0.30.0 -n cnpg-system --create-namespace -f config/k8s/helm/cnpg-values.yaml --wait
   helm upgrade --install keda kedacore/keda --version 2.21.1 -n keda --create-namespace -f config/k8s/helm/keda-values.yaml --wait
   ```

4. 입구·DNS 이중화와 네임스페이스. Traefik 설정은 k3s가 차트를 다시 배포해 적용한다(잠깐 다시 뜬다). CoreDNS는 k3s 기본이 1개라 그 노드가 죽으면 클러스터 안 이름 풀이가 멈춘다(`tests/failover/README.md` c). k3s의 CoreDNS 매니페스트에는 replicas가 없고 노드 분산 규칙이 있어서, 개수만 늘리면 다른 노드에 뜬다.

   ```bash
   kubectl apply -f config/k8s/system/traefik-config.yaml
   kubectl -n kube-system rollout status deploy/traefik
   kubectl -n kube-system scale deploy coredns --replicas=2
   kubectl apply -f config/k8s/base/namespace.yaml
   ```

5. 시크릿·서비스 주소. 서비스 주소는 `terraform output service_url`에서 읽는다(값을 화면에 찍지 않는다). 학교 LLM 키와 GHCR 토큰(`read:packages`)은 있을 때만 넣는다.

   ```bash
   export LLM_API_KEY="$(security find-generic-password -s <LLM 키 항목> -w)"   # 선택
   export GHCR_USER=junsu02 GHCR_TOKEN="$(security find-generic-password -s <GHCR 토큰 항목> -w)"   # 비공개 패키지일 때
   scripts/k8s-secrets.sh
   unset LLM_API_KEY GHCR_TOKEN
   ```

6. DB·앱·입구·NetworkPolicy

   ```bash
   kubectl diff -k config/k8s/base      # 바뀔 내용 확인
   kubectl apply -k config/k8s/base
   kubectl -n ski wait cluster/ski-db --for=condition=Ready --timeout=10m
   ```

   api는 DB가 준비될 때까지, worker는 api가 표를 만들 때까지 몇 번 재시작한다(정상).

7. 객체 저장소

   ```bash
   helm upgrade --install seaweedfs seaweedfs/seaweedfs --version 4.56.0 -n ski -f config/k8s/helm/seaweedfs-values.yaml
   kubectl -n ski rollout status statefulset/seaweedfs-master statefulset/seaweedfs-volume statefulset/seaweedfs-filer --timeout=10m
   ```

8. 버킷 초기화 (여러 번 돌려도 같다. 끝나고 10분 뒤 Job이 지워진다)

   ```bash
   kubectl apply -f config/k8s/jobs/storage-init.yaml
   kubectl -n ski wait job/ski-storage-init --for=condition=complete --timeout=5m
   kubectl -n ski logs job/ski-storage-init
   ```

9. 확인

   ```bash
   kubectl -n ski get pods -o wide        # 노드 분산(DB 2·SeaweedFS 각 3/3/2·web 3이 서로 다른 앱 노드에)
   kubectl -n ski get cluster,pdb,hpa,networkpolicy
   INSECURE=1 scripts/e2e.sh <영상.mp4> "$(terraform -chdir=terraform output -raw service_url)"
   ```

10. (시나리오 S2 v2) 워커 자동 확장

    ```bash
    kubectl apply -k config/k8s/keda
    kubectl -n ski get scaledobject ski-worker   # READY True, 대기 작업이 없으면 워커 0개
    ```

    되돌리기: `kubectl delete -k config/k8s/keda` 후 `kubectl apply -k config/k8s/base`(워커 2개 고정).

11. 관측(Prometheus·Grafana·Alertmanager, kube-prometheus-stack 96.0.0)

    ```bash
    helm repo add prometheus-community https://prometheus-community.github.io/helm-charts && helm repo update prometheus-community
    kubectl apply -f config/k8s/monitoring/namespace.yaml
    scripts/k8s-secrets.sh                      # Grafana 관리자 비밀번호(무작위, monitoring/grafana-admin)만 새로 만든다
    helm upgrade --install kps prometheus-community/kube-prometheus-stack --version 96.0.0 -n monitoring -f config/k8s/helm/monitoring-values.yaml --wait --timeout 10m
    kubectl apply -k config/k8s/monitoring      # 우리 앱 PodMonitor·알림 규칙·대시보드
    kubectl apply -k config/k8s/base            # Prometheus → api·worker·DB 지표 길(NetworkPolicy allow-prometheus)
    ```

    Grafana는 밖에 열지 않는다. VPN에 붙은 내 Mac에서만 port-forward로 본다.

    ```bash
    kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 --decode | pbcopy   # 비밀번호를 클립보드로(화면에 안 찍힘)
    kubectl -n monitoring port-forward svc/kps-grafana 3000:80
    open http://localhost:3000                  # admin / 붙여넣기 → 대시보드 'ski 서비스 한눈에'
    ```

    `config/k8s/monitoring/dashboard.yaml`은 `scripts/make-dashboard.py`가 만든다. 네임스페이스 monitoring만 Pod Security가 privileged다(node-exporter가 노드 지표를 읽는다, 정책의 유일한 예외).

새 이미지 배포: 태그를 새로 push하고(`v0.2.0`) `base/kustomization.yaml`의 `newTag`만 바꾼 뒤 6단계의 diff·apply.

## 로컬 검증 기록 (2026-12-11)

실제 클러스터에 올리기 전에, Mac의 Docker 안에 버리는 k3s v1.36.7(서버 1 + 워커 1, arm64)를 띄워 같은 매니페스트·차트·스크립트로 끝까지 올려 봤다. 노드가 적어 개수만 줄이고(DB 1, SeaweedFS 각 1·복제 000, api·web·worker 1) DB 정책의 노드 대역을 Docker 대역으로 바꿨다. 이미지는 로컬 개발 이미지(arm64)에 배포용 이름을 붙여 넣었다. 끝난 뒤 지웠다.

확인한 것

- Pod Security restricted에서 모든 파드가 만들어짐(CloudNativePG 인스턴스·Job 포함)
- `scripts/k8s-secrets.sh` 두 번 실행: 두 번째는 전부 "이미 있다"
- CloudNativePG 1.31의 `DatabaseRole`이 `ski-db-seaweedfs-password`(username·password)를 만들고, `Database`가 PUBLIC 접속 권한을 회수함(앱 계정 `ski`는 filer DB에 접속 불가)
- filer가 PostgreSQL 저장소(postgres2)를 씀, S3 계정 1개를 Secret에서 읽음, 버킷 초기화 Job 두 번 실행해도 같은 결과
- Traefik 443으로 화면(CSP 헤더 포함)·API·만료 URL 업로드(200). 크기를 바꾼 업로드는 서명 불일치로 403
- 접수 → 워커가 10초 안에 가져가 영상을 받아 분석 → 사람이 없는 합성 영상이라 "스키어를 찾지 못했어요"로 정상 실패
- NetworkPolicy: web→api, worker→DB·S3 열림 / web→DB, worker→SeaweedFS master·API·인터넷(1.1.1.1:443) 막힘
- KEDA: 대기 작업이 없을 때 워커 0개, 접수 7초 뒤 1개로 늘고 28초 뒤 처리 시작
- DB 파드가 메모리 부족으로 재시작된 뒤 api·worker·filer가 스스로 다시 붙음

이 검증에서 고친 것: 워커의 matplotlib 캐시 위치(`MPLCONFIGDIR`), API HPA가 JVM 시작 때 CPU 급증으로 1→3개로 늘던 것(늘리기 전 2분 관찰), kube-linter·checkov가 잡은 anti-affinity·PDB·UID·CPU 상한. Traefik 설정 덧씌우기는 따로 띄운 k3s에서 적용돼 2개·PDB·앱 노드 고정이 되는 것까지 확인했다.

KEDA 오퍼레이터는 시험 중 메모리 부족으로 노드가 버벅일 때 API 서버에 붙지 못하고 재시작을 되풀이했다(CrashLoopBackOff, 5분 대기). 그동안 ScaledObject는 READY가 비어 있었다. 오퍼레이터 파드를 다시 띄우자 바로 READY True가 됐다. 실제 클러스터에서도 KEDA를 켠 뒤에는 `kubectl -n keda get pods`를 먼저 본다.

확인하지 못한 것(실제 클러스터에서 볼 것): 노드 3대에 걸친 배치와 anti-affinity, 노드가 죽을 때 DB 전환·SeaweedFS 2벌 복제, amd64 이미지, 학교 LLM으로 나가는 길, MTU 1450 위의 노드 간 파드 통신.

## 실제 클러스터 설치 기록 (2026-12-11)

위 설치 순서 1~9단계를 사람이 실행했다(이미지 `0.1.0`, CI 첫 실행은 Maven Central 429로 test-api가 실패해 실패한 job만 다시 돌림).

- 배치: DB 2개 app-3·app-1, SeaweedFS master·volume 각 3개가 앱 노드마다 하나, filer 2개 app-3·app-2, web 3개 앱 노드마다 하나, Traefik 2개 app-1·app-2, worker 2개 워커 노드
- api·worker는 DB가 준비되기 전에 3번씩 재시작한 뒤 안정(예상한 동작)
- filer는 DB 저장소(postgres2)를 씀, 버킷 Job 성공(`videos/` 30일)
- `kubectl diff -k config/k8s/base`가 적용 뒤 빈 결과(매니페스트와 클러스터가 같음)
- 끝까지: 합성 영상은 21초 만에 '스키어 없음' 안내, 10초 클립은 5번 모두 done(중앙값 102초, `tests/baseline/README.md`). 코치 한마디가 나와 워커 → 학교 LLM 길도 확인

DB 적용 때 CloudNativePG가 '동기 복제가 없어 주 DB가 죽으면 복제 안 된 마지막 트랜잭션을 잃을 수 있다'고 경고한다. 동기 복제는 복제본이 멈추면 쓰기까지 멈추므로 비동기로 두고, 잃는 양은 페일오버·RPO 시험(리포트 5.2·5.4)에서 잰다.

## 알려진 한계

- 데이터는 각 앱 노드의 루트 디스크(local-path)에 있다. 노드를 아예 잃으면 그 노드의 DB 인스턴스·SeaweedFS 볼륨은 다른 노드의 복제가 이어받지만, 같은 개수로 되돌리려면 죽은 노드의 PVC를 지워 다시 만들게 해야 한다. DB 백업(barman-cloud)과 복구 시험은 측정 단계에서 더한다.
- KEDA는 앱 DB 계정으로 대기 작업 수를 읽는다. 읽기 전용 역할을 따로 두는 것은 개선 과제다.
- 요청 수 제한은 API 전체 상한이다(가상 라우터·VPN이 출발지 주소를 바꿔 IP별 제한이 뜻이 없다).
- TLS는 Traefik 기본 자체 서명 인증서다(도메인 없음).
- web 이미지의 nginx CRITICAL 취약점 5건은 쓰지 않는 기능(메일 프록시·HTTP/2·HTTP/3)과 brotli 라이브러리라 2027-01-31까지 예외로 둔다(`.trivyignore.yaml`). 고친 비루트 이미지가 나오면 올린다.
- 학교 LLM 주소는 IP(220.149.241.197, 2026-12-11 DNS)로 열었다. 바뀌면 코치 칸만 빠지고 리포트는 나온다.
- 워커 로그의 `Fontconfig error: No writable cache directories`는 읽기 전용 루트 때문이며 동작에는 영향이 없다(글꼴을 캐시 없이 읽는다). 캐시 위치를 바꾸는 `XDG_CACHE_HOME`은 모델 경로까지 바꿔서 쓰지 않는다.
