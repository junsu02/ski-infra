# 구성도 docs/architecture/3-deployment.png 의 "Solid Cloud 격리 네트워크"를 만든다.
#   network.tf  격리 네트워크, 가상 라우터의 방화벽·나가는 길·포트포워딩·로드밸런서
#   compute.tf  앱 노드 ×3(k3s 서버 겸용), 워커 노드 ×N(k3s 에이전트)
# 쿠버네티스 안의 것(DB·저장소·앱)은 Helm·매니페스트가 맡는다. Terraform은 VM과 k3s 설치까지다.

locals {
  # 고정 사설 IP: .1은 가상 라우터, 앱 노드 .11~, 워커 노드 .21~
  app_ips    = [for i in range(var.app_count) : cidrhost(var.network_cidr, 11 + i)]
  worker_ips = [for i in range(var.worker_count) : cidrhost(var.network_cidr, 21 + i)]

  # SSH 포트포워딩: 공용 IP의 2201~ → 앱 노드 22, 2211~ → 워커 노드 22
  app_ssh_ports    = [for i in range(var.app_count) : 2201 + i]
  worker_ssh_ports = [for i in range(var.worker_count) : 2211 + i]

  # 서비스(443)를 받을 공용 IP. 기본은 가상 라우터의 Source NAT IP 하나에 모두 단다
  admin_ip_id   = cloudstack_network.main.source_nat_ip_id
  admin_ip      = cloudstack_network.main.source_nat_ip_address
  service_ip_id = var.separate_service_ip ? cloudstack_ipaddress.service[0].id : local.admin_ip_id
  service_ip    = var.separate_service_ip ? cloudstack_ipaddress.service[0].ip_address : local.admin_ip

  # 서비스(443) 출발 대역. 따로 정하지 않으면 관리 포트와 같다(학교 VPN을 거친 접속)
  service_cidrs = var.service_cidrs != null ? var.service_cidrs : var.admin_cidrs

  # 모든 노드에 붙이는 태그(정책 policy/terraform.rego가 project·role을 요구한다)
  tags = {
    project    = "ski-infra"
    managed-by = "terraform"
  }
}

data "cloudstack_zone" "main" {
  filter {
    name  = "name"
    value = var.zone_name
  }
}

data "cloudstack_template" "ubuntu" {
  template_filter = "featured"

  filter {
    name  = "name"
    value = var.template_name_regex
  }
}
