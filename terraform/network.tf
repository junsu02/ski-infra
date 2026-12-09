# 격리 네트워크와 가상 라우터(VR) 규칙.
# 사용자 경로: 서비스 대역 → 공용 IP:443 → (LB) 앱 노드 3대의 443(ingress)
# 관리 경로:   VPN 대역   → 공용 IP:6443 → (LB) 앱 노드 3대의 k3s API
#              VPN 대역   → 공용 IP:2201~ → (포트포워딩) 각 노드의 22
# 나가는 길:   기본 차단(오퍼링의 egress 기본 정책이 Deny) + 필요한 포트만 연다

resource "cloudstack_network" "main" {
  name             = "${var.name_prefix}-net"
  display_text     = "ski-infra 격리 네트워크 (Terraform)"
  cidr             = var.network_cidr
  network_offering = var.network_offering
  zone             = data.cloudstack_zone.main.name

  # 가상 라우터의 대표 공용 IP(Source NAT)를 받아 source_nat_ip_id로 돌려준다
  source_nat_ip = true

  tags = local.tags
}

# 서비스용 공용 IP를 따로 받을 때만 만든다(variables.tf separate_service_ip)
resource "cloudstack_ipaddress" "service" {
  count      = var.separate_service_ip ? 1 : 0
  network_id = cloudstack_network.main.id
  zone       = data.cloudstack_zone.main.name
  tags       = local.tags
}

# 가상 라우터(VR)는 이 네트워크에 첫 VM을 만들 때 함께 뜬다. VR이 뜨는 도중에 방화벽 규칙을 넣으면
# "Failed to create firewall rule"(errorcode 530)로 일부 규칙이 빠진다(2026-12-09 첫 apply, ai-log 사례 18).
# 그래서 아래 방화벽 규칙은 앱 노드 VM이 다 만들어진 뒤(VR이 Running)에 만든다. 로드밸런서·포트포워딩은
# VM을 참조하므로 원래 그 뒤에 만들어진다. 그동안 VM은 나가는 길이 막혀 있어, cloud-init이 k3s 설치 파일을
# 받을 수 있을 때까지 기다린다(templates/k3s-node.yaml.tftpl).

# ---- 나가는 길 ----
# CloudStack egress 규칙의 cidr_list는 출발지(이 네트워크)다. provider 0.5.0에는 목적지 대역 인자가 없어
# 목적지는 열린 채 포트로만 좁힌다. 파드 단위의 목적지 제한은 NetworkPolicy가 맡는다(SPEC 7장).
resource "cloudstack_egress_firewall" "egress" {
  network_id = cloudstack_network.main.id

  rule {
    cidr_list = [var.network_cidr]
    protocol  = "tcp"
    ports     = var.egress_ports.tcp
  }

  rule {
    cidr_list = [var.network_cidr]
    protocol  = "udp"
    ports     = var.egress_ports.udp
  }

  depends_on = [cloudstack_instance.app] # VR이 뜬 뒤에(위 설명)
}

# ---- 들어오는 길(가상 라우터 방화벽) ----
resource "cloudstack_firewall" "admin" {
  ip_address_id = local.admin_ip_id

  # k3s API(로드밸런서로 앱 노드 3대에 나눈다)
  rule {
    cidr_list = var.admin_cidrs
    protocol  = "tcp"
    ports     = ["6443"]
  }

  # 노드 SSH(포트포워딩)
  rule {
    cidr_list = var.admin_cidrs
    protocol  = "tcp"
    ports     = [for p in concat(local.app_ssh_ports, local.worker_ssh_ports) : tostring(p)]
  }

  # 서비스용 IP를 따로 두지 않으면 같은 IP에 443도 연다
  dynamic "rule" {
    for_each = var.separate_service_ip ? [] : [1]
    content {
      cidr_list = local.service_cidrs
      protocol  = "tcp"
      ports     = ["443"]
    }
  }

  depends_on = [cloudstack_instance.app] # VR이 뜬 뒤에
}

resource "cloudstack_firewall" "service" {
  count         = var.separate_service_ip ? 1 : 0
  ip_address_id = local.service_ip_id

  rule {
    cidr_list = local.service_cidrs
    protocol  = "tcp"
    ports     = ["443"]
  }

  depends_on = [cloudstack_instance.app] # VR이 뜬 뒤에
}

# ---- 로드밸런서(가상 라우터) ----
# 앱 노드마다 k3s ServiceLB가 ingress(Traefik)의 443을 노드 포트로 연다(templates/k3s-node.yaml.tftpl의 enablelb 라벨).
resource "cloudstack_loadbalancer_rule" "https" {
  name          = "${var.name_prefix}-https"
  description   = "서비스 443 → 앱 노드 ingress"
  ip_address_id = local.service_ip_id
  network_id    = cloudstack_network.main.id
  algorithm     = "roundrobin"
  protocol      = "tcp"
  public_port   = 443
  private_port  = 443
  member_ids    = cloudstack_instance.app[*].id
}

resource "cloudstack_loadbalancer_rule" "kube_api" {
  name          = "${var.name_prefix}-kube-api"
  description   = "kubectl 6443 → 앱 노드 k3s API"
  ip_address_id = local.admin_ip_id
  network_id    = cloudstack_network.main.id
  algorithm     = "roundrobin"
  protocol      = "tcp"
  public_port   = 6443
  private_port  = 6443
  member_ids    = cloudstack_instance.app[*].id
}

# ---- 노드 SSH 포트포워딩 ----
resource "cloudstack_port_forward" "ssh" {
  ip_address_id = local.admin_ip_id

  dynamic "forward" {
    for_each = { for i, vm in cloudstack_instance.app : local.app_ssh_ports[i] => vm.id }
    content {
      protocol           = "tcp"
      public_port        = forward.key
      private_port       = 22
      virtual_machine_id = forward.value
    }
  }

  dynamic "forward" {
    for_each = { for i, vm in cloudstack_instance.worker : local.worker_ssh_ports[i] => vm.id }
    content {
      protocol           = "tcp"
      public_port        = forward.key
      private_port       = 22
      virtual_machine_id = forward.value
    }
  }
}
