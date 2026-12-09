output "admin_ip" {
  description = "가상 라우터 공용 IP(교내망 주소). kubectl·SSH가 이 주소로 들어온다. 캡처할 때 가린다"
  value       = local.admin_ip
}

output "service_url" {
  description = "서비스 주소(ingress 443)"
  value       = "https://${local.service_ip}"
}

output "kube_api_url" {
  description = "kubeconfig의 server 값. 앱 노드 3대로 나눠 보낸다"
  value       = "https://${local.admin_ip}:6443"
}

output "nodes" {
  description = "노드별 사설 IP와 SSH 접속 명령(VPN 연결 상태에서)"
  value = merge(
    { for i, vm in cloudstack_instance.app : vm.name => {
      role       = "app"
      private_ip = vm.ip_address
      ssh        = "ssh -p ${local.app_ssh_ports[i]} ubuntu@${local.admin_ip}"
    } },
    { for i, vm in cloudstack_instance.worker : vm.name => {
      role       = "worker"
      private_ip = vm.ip_address
      ssh        = "ssh -p ${local.worker_ssh_ports[i]} ubuntu@${local.admin_ip}"
    } },
  )
}
