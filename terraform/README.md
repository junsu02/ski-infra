# terraform — Solid Cloud 격리 네트워크와 k3s 노드

구성도 `docs/architecture/3-deployment.png`의 바깥 상자(격리 네트워크·가상 라우터·노드)를 만든다. 쿠버네티스 안의 것(DB·저장소·앱·KEDA·관측)은 다음 단계의 Helm·매니페스트가 맡는다.

## 만드는 것

| 구성도 이름 | 자원 | 파일 |
|---|---|---|
| Solid Cloud 격리 네트워크 | `cloudstack_network.main` (192.168.50.0/24, 가상 라우터 Source NAT IP 하나) | `network.tf` |
| 가상 라우터: 방화벽 | `cloudstack_firewall.admin` — 443은 서비스 대역, 6443·SSH(2201~)는 VPN 대역(10.8.0.0/24)만 | `network.tf` |
| 가상 라우터: 로드밸런서 | `cloudstack_loadbalancer_rule.https`(443), `.kube_api`(6443) → 앱 노드 3대 | `network.tf` |
| 나가는 길 | `cloudstack_egress_firewall.egress` — 기본 차단, TCP 80·443, UDP 53·123만 | `network.tf` |
| 노드 SSH | `cloudstack_port_forward.ssh` — 2201~2203 → 앱 노드, 2211~ → 워커 노드 | `network.tf` |
| 앱 노드 ×3 (k3s 서버·etcd 겸용) | `cloudstack_instance.app` (Medium, 고정 IP .11~.13) | `compute.tf` |
| 워커 노드 ×2~N (워커 전용 taint) | `cloudstack_instance.worker` (Medium, 고정 IP .21~) | `compute.tf` |
| 물리 호스트 분산 (S1 v2) | `cloudstack_affinity_group.app`·`.worker` (`use_anti_affinity = true`일 때만) | `compute.tf` |

- k3s는 cloud-init(`templates/k3s-node.yaml.tftpl`)으로 설치한다. 앱 노드 1이 클러스터를 만들고(`cluster-init`), 나머지는 앱 노드 1의 고정 IP로 합류한다. 설치 스크립트는 고정한 릴리스 태그(`v1.36.7+k3s1`)에서 받는다.
- 앱 노드에만 `svccontroller.k3s.cattle.io/enablelb=true` 라벨을 붙여 ingress(Traefik)의 443이 앱 노드에서만 열린다. 가상 라우터 LB가 이 셋으로 나눠 보낸다.
- 워커 노드는 `role=worker:NoSchedule` taint가 있어 toleration이 있는 워커 파드만 올라간다.
- 비밀번호 로그인은 끄고 SSH 공개키만 넣는다. etcd의 Secret은 암호화한다(`secrets-encryption`).

## 준비

1. OpenVPN에 연결한다. Terraform API 호출과 노드 접속 모두 VPN 안에서만 된다.
2. 비밀 값은 환경 변수로 넣는다. 파일에 적지 않는다.
   ```bash
   export TF_VAR_api_key=...      # 콘솔 > 프로필 > 사용자 상세 > API 키
   export TF_VAR_secret_key=...
   export TF_VAR_k3s_token="$(openssl rand -hex 32)"   # destroy 전까지 같은 값을 쓴다
   ```
3. `cp terraform.tfvars.example terraform.tfvars` 후 `name_prefix`와 `ssh_public_key`를 채운다(`terraform.tfvars`는 git이 무시한다).
4. 할당량: 기본값(Medium 5대)은 10 vCPU·20GB라 학생 기본 한도(6 vCPU·12GB)를 넘는다. 증설 전에는 `app_count = 1`, `worker_count = 1`로 2대(4 vCPU·8GB)만 띄울 수 있다.

## 명령

```bash
scripts/tf-check.sh          # fmt·validate·tflint·trivy·checkov·정책 단위 시험 (인프라 변경 없음)
scripts/tf-check.sh plan     # + plan을 떠서 정책 검사 (키·VPN 필요)
cd terraform && terraform plan -out tfplan   # 사람이 plan을 읽고
terraform apply tfplan                       # 사람이 실행한다 (AI는 apply·destroy를 실행하지 않는다)
terraform output
```

kubeconfig는 저장소 밖에 둔다(관리자 인증서가 들어 있다).

```bash
ssh -p 2201 ubuntu@<admin_ip> sudo cat /etc/rancher/k3s/k3s.yaml \
  | sed "s#https://127.0.0.1:6443#https://<admin_ip>:6443#" > ~/.kube/ski-infra.yaml
KUBECONFIG=~/.kube/ski-infra.yaml kubectl get nodes -o wide
```

destroy → apply 재현 시간(채점 3.2)은 W9 G단계처럼 `time terraform destroy`, `time terraform apply`, 노드에서 `time cloud-init status --wait`를 재서 `tests/`에 남긴다.

## 검사 결과 (2026-12-09, 이 커밋 기준)

| 검사 | 결과 | 비고 |
|---|---|---|
| `terraform fmt -check` / `validate` | 통과 | |
| tflint 0.66.0 (terraform 규칙 `all`) | 0건 | cloudstack 전용 플러그인은 없다 |
| trivy config 0.76.2 | 0건 | cloudstack 규칙이 없다 |
| checkov 3.4.14 | 검사 대상 0개 | cloudstack 규칙이 없다. AWS 보안 그룹을 0.0.0.0/0에 연 예제로 돌려 3건을 잡는 것은 확인했다 |
| conftest verify (정책 단위 시험) | 8/8 통과 | 규칙마다 일부러 어긴 입력이 걸리는지 본다 |

범용 정적 분석기에는 CloudStack 규칙이 없어서, 이 코드의 실질적인 검사는 직접 쓴 정책(`policy/terraform.rego`)이 맡는다.
- 관리 포트를 0.0.0.0/0에 열지 않는다(443만 예외)
- 프로토콜 `all` 규칙 금지
- 오퍼링은 Small·Medium만
- VM 10대 이하
- VM에 `project`·`role` 태그

실제 plan에 대한 `conftest test`는 키를 넣은 첫 plan 때 돌린다.

## 첫 apply 때 확인할 것

수업 실습에서 해 보지 않은 것들이라 아직 실제 환경에서 확인하지 못했다.

- **Source NAT IP에 로드밸런서 규칙을 걸 수 있는지:** 안 되면 `separate_service_ip = true`로 서비스용 IP를 따로 받는다(공용 IP 할당량 확인).
- **로드밸런서가 죽은 노드를 빼는지:** 상태 확인 설정이 provider에 없다.
- **격리 네트워크 위 k3s:** W11의 CKS는 격리망에서 MTU 불일치로 멈췄다. 이 네트워크의 인터페이스 MTU는 1450이고(W1), flannel VXLAN은 인터페이스 MTU에서 50을 빼서 쓴다. 첫 apply 뒤 파드 간 통신으로 확인한다.
- **`host anti-affinity` 그룹 지원 여부**와 **루트 디스크 50GB × 3의 저장소 한도**.

## 알려진 한계

- 나가는 길은 목적지가 아니라 포트로만 좁힌다. provider 0.5.0의 egress 규칙은 출발지 대역(`cidr_list`)만 받는다. 파드 단위의 목적지 제한(워커만 학교 LLM으로)은 NetworkPolicy로 한다.
- k3s 합류 토큰이 VM user_data에 들어간다. 같은 계정으로 CloudStack API를 볼 수 있는 사람은 읽을 수 있다. state에도 남는다(state는 커밋하지 않는다).
- 새 노드는 앱 노드 1의 IP로 합류한다. 앱 노드 1이 죽은 동안에는 워커를 새로 붙일 수 없다. 이미 붙은 노드는 다른 서버로 계속 붙어 있다.
