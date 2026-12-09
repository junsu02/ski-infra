# 노드 VM. 구성도의 "앱 노드 ×3 · k3s 서버(etcd) 겸용"과 "워커 노드 ×2~N · 워커 전용(taint)".
# k3s는 cloud-init으로 설치한다(templates/k3s-node.yaml.tftpl). 앱 노드 1이 클러스터를 만들고(cluster-init),
# 나머지 앱 노드와 워커 노드는 앱 노드 1의 고정 IP로 합류한다.

locals {
  k3s_install_url = "https://raw.githubusercontent.com/k3s-io/k3s/${urlencode(var.k3s_version)}/install.sh"
  first_server    = "https://${local.app_ips[0]}:6443"

  # 앱 노드: k3s 서버. ServiceLB(enablelb)가 ingress 443을 이 노드들에만 연다 → 가상 라우터 LB의 대상
  app_k3s_config = [for i in range(var.app_count) : merge(
    {
      token                   = var.k3s_token
      node-ip                 = local.app_ips[i]
      tls-san                 = distinct([local.admin_ip, local.service_ip, local.app_ips[i]])
      node-label              = ["role=app", "svccontroller.k3s.cattle.io/enablelb=true"]
      secrets-encryption      = true
      write-kubeconfig-mode   = "0600"
      etcd-snapshot-retention = 10 # 12시간마다 찍는 etcd 스냅숏을 10개 남긴다(기본 5)
    },
    i == 0 ? { cluster-init = true } : { server = local.first_server },
  )]

  # 워커 노드: k3s 에이전트. taint로 워커 파드(toleration 있음)만 올라온다
  worker_k3s_config = [for i in range(var.worker_count) : {
    token      = var.k3s_token
    server     = local.first_server
    node-ip    = local.worker_ips[i]
    node-label = ["role=worker"]
    node-taint = ["role=worker:NoSchedule"]
  }]
}

resource "cloudstack_affinity_group" "app" {
  count       = var.use_anti_affinity ? 1 : 0
  name        = "${var.name_prefix}-app-spread"
  description = "앱 노드를 서로 다른 물리 호스트에"
  type        = "host anti-affinity"
}

resource "cloudstack_affinity_group" "worker" {
  count       = var.use_anti_affinity ? 1 : 0
  name        = "${var.name_prefix}-worker-spread"
  description = "워커 노드를 서로 다른 물리 호스트에"
  type        = "host anti-affinity"
}

# 루트 디스크 크기는 지정하지 않는다. 50GB·30GB를 지정해도 Solid Cloud는 20GB로 만들었고(2026-12-09 첫 apply),
# 다음 plan마다 '20 → 50, 교체'가 떠서 VM을 계속 다시 만들려 했다. 크기는 템플릿·오퍼링이 정한다.
resource "cloudstack_instance" "app" {
  count = var.app_count

  name               = "${var.name_prefix}-app-${count.index + 1}"
  display_name       = "${var.name_prefix}-app-${count.index + 1}"
  service_offering   = var.app_offering
  template           = data.cloudstack_template.ubuntu.id
  zone               = data.cloudstack_zone.main.name
  network_id         = cloudstack_network.main.id
  ip_address         = local.app_ips[count.index]
  affinity_group_ids = var.use_anti_affinity ? [cloudstack_affinity_group.app[0].id] : null
  expunge            = true # destroy 때 휴지통에 두지 않아 할당량을 바로 돌려받는다(W9)

  user_data = templatefile("${path.module}/templates/k3s-node.yaml.tftpl", {
    hostname       = "${var.name_prefix}-app-${count.index + 1}"
    ssh_public_key = var.ssh_public_key
    k3s_role       = "server"
    k3s_version    = var.k3s_version
    install_url    = local.k3s_install_url
    config_b64     = base64encode(yamlencode(local.app_k3s_config[count.index]))
  })

  tags = merge(local.tags, { role = "app" })
}

resource "cloudstack_instance" "worker" {
  count = var.worker_count

  name               = "${var.name_prefix}-worker-${count.index + 1}"
  display_name       = "${var.name_prefix}-worker-${count.index + 1}"
  service_offering   = var.worker_offering
  template           = data.cloudstack_template.ubuntu.id
  zone               = data.cloudstack_zone.main.name
  network_id         = cloudstack_network.main.id
  ip_address         = local.worker_ips[count.index]
  affinity_group_ids = var.use_anti_affinity ? [cloudstack_affinity_group.worker[0].id] : null
  expunge            = true

  user_data = templatefile("${path.module}/templates/k3s-node.yaml.tftpl", {
    hostname       = "${var.name_prefix}-worker-${count.index + 1}"
    ssh_public_key = var.ssh_public_key
    k3s_role       = "agent"
    k3s_version    = var.k3s_version
    install_url    = local.k3s_install_url
    config_b64     = base64encode(yamlencode(local.worker_k3s_config[count.index]))
  })

  tags = merge(local.tags, { role = "worker" })

  # 워커는 앱 노드 1이 클러스터를 만든 뒤에 합류한다
  depends_on = [cloudstack_instance.app]
}
