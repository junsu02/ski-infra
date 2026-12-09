# terraform — Solid Cloud 격리 네트워크와 k3s 노드

구성도 `docs/architecture/3-deployment.png`의 바깥 상자(격리 네트워크·가상 라우터·노드)를 만든다. 쿠버네티스 안의 것(DB·저장소·앱·KEDA·관측)은 다음 단계의 Helm·매니페스트가 맡는다.

## 만드는 것

| 구성도 이름 | 자원 | 파일 |
|---|---|---|
| Solid Cloud 격리 네트워크 | `cloudstack_network.main` (192.168.50.0/24, 가상 라우터 Source NAT IP 하나) | `network.tf` |
| 가상 라우터: 방화벽 | `cloudstack_firewall.admin` — 443·6443·SSH(2201~) 모두 학교 VPN을 거친 접속(`admin_cidrs`)만 | `network.tf` |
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
- 만드는 순서: 네트워크 → 앱 노드 VM(이때 가상 라우터가 함께 뜬다) → 방화벽·나가는 길 규칙, 워커 노드 VM → 로드밸런서·포트포워딩. 가상 라우터가 뜨는 도중에 규칙을 넣으면 실패해서 규칙을 앱 노드 뒤로 뒀다. 그래서 VM은 만들어진 뒤 잠깐 나가는 길이 막혀 있고, cloud-init은 k3s 설치 파일을 받을 때까지 10초 간격으로 최대 10분 기다린다.
- 루트 디스크 크기는 지정하지 않는다. Solid Cloud는 지정값을 무시하고 노드마다 20GB로 만든다.

## 준비

1. OpenVPN에 연결한다. Terraform API 호출과 노드 접속 모두 VPN 안에서만 된다.
2. 비밀 값은 macOS 키체인에 한 번 넣고, 터미널마다 환경 변수로 불러온다. 파일에 적지 않는다. API Key·Secret Key는 콘솔 오른쪽 위 프로필 > 사용자 상세 > API 키 생성에서 받는다(W9 실습 6쪽).
   ```bash
   # 한 번만. 붙여넣은 값은 화면·셸 기록에 남지 않고 글자 수만 보인다
   read -rs "k?API Key: "; echo; echo "${#k}자"; security add-generic-password -U -a "$USER" -s ski-infra-api-key -w "$k"; unset k
   read -rs "k?Secret Key: "; echo; echo "${#k}자"; security add-generic-password -U -a "$USER" -s ski-infra-secret-key -w "$k"; unset k
   security add-generic-password -a "$USER" -s ski-infra-k3s-token -w "$(openssl rand -hex 32)"   # destroy 전까지 같은 값

   # 터미널마다
   export TF_VAR_api_key="$(security find-generic-password -a "$USER" -s ski-infra-api-key -w)"
   export TF_VAR_secret_key="$(security find-generic-password -a "$USER" -s ski-infra-secret-key -w)"
   export TF_VAR_k3s_token="$(security find-generic-password -a "$USER" -s ski-infra-k3s-token -w)"
   echo ${#TF_VAR_api_key} ${#TF_VAR_secret_key} ${#TF_VAR_k3s_token}   # 셋 다 0이 아니어야 한다
   ```
   `security add-generic-password ... -w`를 맨 끝에 두고 값을 묻게 했을 때 빈 값이 저장된 적이 있다(원인 미확인, provider가 "api_key ... should all have values"로 멈춘다). 그래서 셸이 값을 받아 글자 수를 보고 저장한다.
3. 이 과제 전용 SSH 키를 만들고(`ssh-keygen -t ed25519 -f ~/.ssh/ski-infra -C ski-infra`), `cp terraform.tfvars.example terraform.tfvars` 후 `name_prefix`와 `ssh_public_key`(`~/.ssh/ski-infra.pub` 내용)를 채운다(`terraform.tfvars`는 git이 무시한다).
4. 할당량: 기본값(Medium 5대)은 10 vCPU·20GB다. 계정 한도는 증설로 16 vCPU·32GB·VM 16대라(2026-12-09 콘솔 확인) 관측 노드 1대와 S2 시연용 워커 2대까지 더할 수 있다. 학생 기본 한도(6 vCPU·12GB)라면 `app_count = 1`, `worker_count = 1`로 2대만 띄운다.
5. 관리 포트 출발 주소(`admin_cidrs`): 학교 VPN은 접속을 VPN 대역(10.8.0.0/24) 그대로가 아니라 **VPN 서버의 내부망 주소 하나**(10.0.0.x)로 바꿔 보낸다. 실습 자료(W1)대로 10.8.0.0/24를 열면 SSH·kubectl·443이 모두 시간 초과가 난다. 처음 한 번은 W1 실습 26쪽의 임시 진단처럼 넓혀서 찾는다.
   ```bash
   # terraform.tfvars에 임시로 admin_cidrs = ["10.0.0.0/8"] → plan·apply 후
   ssh -i ~/.ssh/ski-infra -p 2201 ubuntu@<admin_ip> 'echo $SSH_CONNECTION'   # 첫 값이 가상 라우터가 보는 내 주소
   # admin_cidrs = ["<그 주소>/32"]로 바꾸고 다시 plan·apply
   ```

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
ssh -i ~/.ssh/ski-infra -p 2201 ubuntu@<admin_ip> sudo cat /etc/rancher/k3s/k3s.yaml \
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

## 첫 apply에서 확인한 것 (2026-12-09)

- **결과:** 고친 코드로 destroy 후 다시 만든 apply는 에러 없이 1분 12초에 끝났다(11개 자원). 앱 노드 1의 `cloud-init status`는 `done`, 오류 없음. 노드 5대가 모두 `Ready`(k3s v1.36.7+k3s1, 앱 노드 3대가 `control-plane,etcd`), kubectl은 가상 라우터 IP의 6443 로드밸런서를 거쳐 붙는다. Traefik의 ServiceLB 파드(`svclb-traefik`)는 `enablelb` 라벨을 붙인 앱 노드 3대에만 떴다. 걸린 시간은 이번에는 재지 못했고, 다음 destroy → apply에서 destroy·apply·5대 Ready까지를 잰다.
- **VPN 출발 주소:** 방화벽을 VPN 대역(10.8.0.0/24)으로 열었더니 VPN이 연결되고 경로도 VPN(utun)을 타는데 443·6443·2201이 모두 시간 초과였다. 콘솔에서 네트워크·방화벽·포트포워딩·로드밸런서·VM이 모두 정상(Active·Running)인 것을 본 뒤, 휴대폰 핫스팟으로 바꿔도 같아서 와이파이 문제가 아님을 확인했다. W1 실습 26쪽의 임시 진단대로 `10.0.0.0/8`까지 넓히자 바로 열렸고, VM에서 본 출발지(`$SSH_CONNECTION`)는 VPN 서버의 내부망 주소 하나였다. 그래서 `admin_cidrs`를 기본값 없는 필수 변수로 바꾸고 그 주소/32를 tfvars에 적는다(준비 5).
- **Source NAT IP에 로드밸런서 규칙:** 걸린다(443·6443). 서비스용 IP를 따로 받지 않아도 된다.
- **방화벽 규칙과 가상 라우터:** 규칙을 VM과 동시에 만들었더니 나가는 길 규칙 4개 중 2개(UDP 123, TCP 443), 관리 규칙 중 SSH가 `Failed to create firewall rule`(errorcode 530)로 빠졌다. VM 뒤에 만든 로드밸런서·포트포워딩은 성공했다. 가상 라우터가 뜨는 도중이었던 것으로 보고(추정) 규칙을 앱 노드 VM 뒤로 옮겼다. 나가는 TCP 443이 빠져 k3s 설치 파일도 받지 못했을 것이라, cloud-init이 받을 때까지 기다리게 했다(ai-log 사례 18).
- **루트 디스크:** 50GB·30GB를 지정해도 20GB로 만들어졌고, 다음 plan이 VM 5대를 모두 교체하려 했다. 크기 지정을 뺐다(ai-log 사례 19).

## 아직 확인할 것

- **로드밸런서가 죽은 노드를 빼는지:** 상태 확인 설정이 provider에 없다.
- **격리 네트워크 위 k3s:** W11의 CKS는 격리망에서 MTU 불일치로 멈췄다. 이 네트워크의 인터페이스 MTU는 1450이고(W1), flannel VXLAN은 인터페이스 MTU에서 50을 빼서 쓴다. 노드 5대가 Ready이고 CoreDNS·Traefik이 Running인 것까지는 봤다. 다른 노드의 파드끼리 큰 응답을 주고받는 통신은 앱을 배포하면서 확인한다.
- **`host anti-affinity` 그룹 지원 여부**, **데이터 디스크(`cloudstack_disk`)용 디스크 오퍼링과 저장소 한도**.

## 알려진 한계

- 나가는 길은 목적지가 아니라 포트로만 좁힌다. provider 0.5.0의 egress 규칙은 출발지 대역(`cidr_list`)만 받는다. 파드 단위의 목적지 제한(워커만 학교 LLM으로)은 NetworkPolicy로 한다.
- k3s 합류 토큰이 VM user_data에 들어간다. 같은 계정으로 CloudStack API를 볼 수 있는 사람은 읽을 수 있다. state에도 남는다(state는 커밋하지 않는다).
- 학교 VPN 사용자는 모두 같은 출발 주소로 들어오므로 가상 라우터 방화벽은 'VPN 사용자 전체'까지만 좁힌다. 그 안에서는 SSH 공개키(비밀번호 로그인 없음)와 k3s 클라이언트 인증서(kubeconfig)가 나를 구분한다.
- 루트 디스크가 20GB라 DB·SeaweedFS·etcd·이미지가 모두 앱 노드 루트 디스크에 놓인다. 시험 영상만 두는 과제 기간에는 충분하지만, 운영 규모(시즌 끝 약 220GB의 2벌)는 데이터 디스크를 붙여야 한다.
- 부팅 때 apt 갱신을 하지 않는다(나가는 길이 열리기 전이다). 보안 갱신은 노드에서 따로 하거나 노드를 새로 만든다.
- 새 노드는 앱 노드 1의 IP로 합류한다. 앱 노드 1이 죽은 동안에는 워커를 새로 붙일 수 없다. 이미 붙은 노드는 다른 서버로 계속 붙어 있다.
