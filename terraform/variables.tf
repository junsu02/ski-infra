# ---- 접속 ----

variable "api_url" {
  description = "Solid Cloud(CloudStack) API 주소"
  type        = string
  default     = "https://dku.kloud.zone/client/api"
}

variable "api_key" {
  description = "CloudStack API Key. TF_VAR_api_key로 넣는다"
  type        = string
  sensitive   = true
}

variable "secret_key" {
  description = "CloudStack Secret Key. TF_VAR_secret_key로 넣는다"
  type        = string
  sensitive   = true
}

# ---- 이름·위치 ----

variable "name_prefix" {
  description = "자원 이름 앞에 붙인다. 같은 도메인의 다른 계정과 겹치지 않게 짓는다(예: ski-학번)"
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,30}$", var.name_prefix))
    error_message = "소문자·숫자·하이픈만, 2~31자로 짓는다(VM 호스트 이름에 쓴다)."
  }
}

variable "zone_name" {
  description = "CloudStack zone 이름"
  type        = string
  default     = "DKU"
}

variable "template_name_regex" {
  description = "VM 템플릿 이름 정규식. 앵커가 없으면 Ubuntu_24.04_VSCode 같은 다른 템플릿이 걸린다(W9)"
  type        = string
  default     = "^Ubuntu_24.04$"
}

# ---- 네트워크·접근 ----

variable "network_offering" {
  description = "격리 네트워크 오퍼링. 학생 계정에서 켜져 있는 Isolated 오퍼링은 이것 하나다(W1)"
  type        = string
  default     = "DefaultIsolatedNetworkOfferingWithSourceNatService"
}

variable "network_cidr" {
  description = "격리 네트워크 대역. 노드 사설 IP는 이 안에서 고정으로 준다(locals)"
  type        = string
  default     = "192.168.50.0/24"

  validation {
    condition     = can(cidrhost(var.network_cidr, 0))
    error_message = "CIDR 형식이어야 한다(예: 192.168.50.0/24)."
  }
}

variable "admin_cidrs" {
  description = "SSH·kubectl(6443)을 허용할 출발 대역. 학교 VPN 대역이다(W1: 10.8.0.0/24)"
  type        = list(string)
  default     = ["10.8.0.0/24"]

  validation {
    condition     = !contains(var.admin_cidrs, "0.0.0.0/0")
    error_message = "관리 포트를 0.0.0.0/0에 열지 않는다."
  }
}

variable "service_cidrs" {
  description = "서비스(443)를 허용할 출발 대역. 가상 라우터 공용 IP는 교내망(10.0.0.0/16) 주소라 교내·VPN에서만 닿는다"
  type        = list(string)
  default     = ["10.8.0.0/24"]
}

variable "egress_ports" {
  description = "노드가 밖으로 나갈 수 있는 포트(프로토콜별). provider 0.5.0은 목적지 대역을 받지 못해 포트로만 좁힌다"
  type = object({
    tcp = list(string)
    udp = list(string)
  })
  default = {
    tcp = ["80", "443"] # 패키지·k3s·이미지 내려받기, 학교 LLM(HTTPS)
    udp = ["53", "123"] # DNS, NTP
  }
}

variable "separate_service_ip" {
  description = "true면 서비스(443)용 공용 IP를 따로 받는다. false면 가상 라우터의 Source NAT IP 하나에 모든 규칙을 단다"
  type        = bool
  default     = false
}

# ---- 노드 ----

variable "app_count" {
  description = "앱 노드 수. k3s 서버(내장 etcd)를 겸하므로 1 또는 3(홀수)만 쓴다"
  type        = number
  default     = 3

  validation {
    condition     = contains([1, 3], var.app_count)
    error_message = "etcd 과반을 위해 1 또는 3만 쓴다."
  }
}

variable "worker_count" {
  description = "워커 노드 수. 노드는 이 값으로(분 단위), 워커 파드는 KEDA로(초 단위) 늘린다"
  type        = number
  default     = 2

  validation {
    condition     = var.worker_count >= 0 && var.worker_count <= 7
    error_message = "0~7대. 7대는 피크 시간당 90건 기준의 계산값이다(SPEC 8장)."
  }
}

variable "app_offering" {
  description = "앱 노드 컴퓨트 오퍼링 이름"
  type        = string
  default     = "Medium"
}

variable "worker_offering" {
  description = "워커 노드 컴퓨트 오퍼링 이름"
  type        = string
  default     = "Medium"
}

variable "app_root_disk_gb" {
  description = "앱 노드 루트 디스크(GB). DB·SeaweedFS 볼륨(local-path)이 여기에 놓인다"
  type        = number
  default     = 50
}

variable "worker_root_disk_gb" {
  description = "워커 노드 루트 디스크(GB). 워커 이미지(모델 포함)와 작업 임시 파일"
  type        = number
  default     = 30
}

variable "use_anti_affinity" {
  description = "같은 역할의 노드를 다른 물리 호스트에 나눈다(host anti-affinity). 학교 클라우드 지원 확인 후 켠다(S1 v2)"
  type        = bool
  default     = false
}

variable "ssh_public_key" {
  description = "노드의 ubuntu 계정에 넣을 SSH 공개키 한 줄(공개키라 비밀이 아니다). 비밀번호 로그인은 끈다"
  type        = string

  validation {
    condition     = can(regex("^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256) ", var.ssh_public_key))
    error_message = "OpenSSH 공개키 한 줄이어야 한다(예: ssh-ed25519 AAAA...)."
  }
}

# ---- k3s ----

variable "k3s_version" {
  description = "k3s 릴리스 태그. 설치 스크립트도 같은 태그에서 받는다"
  type        = string
  default     = "v1.36.7+k3s1"
}

variable "k3s_token" {
  description = "k3s 노드 합류 토큰. TF_VAR_k3s_token으로 넣는다(예: openssl rand -hex 32)"
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.k3s_token) >= 32
    error_message = "32자 이상의 무작위 값을 쓴다."
  }
}
