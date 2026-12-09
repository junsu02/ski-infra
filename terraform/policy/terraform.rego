# Policy as Code: terraform plan 결과(JSON)를 검사한다. apply 전에 사람이 plan과 함께 본다.
#   terraform plan -out tf.plan && terraform show -json tf.plan > plan.json
#   conftest test plan.json -p policy
# 규칙을 고치면 conftest verify -p policy 로 일부러 어긴 입력이 걸리는지 확인한다(terraform_test.rego).
package main

open_world := {"0.0.0.0/0", "::/0"}

# 비용·할당량 상한: 컴퓨트 오퍼링과 VM 수
allowed_offerings := {"Small", "Medium"}

max_instances := 10

required_tags := {"project", "role"}

# 만들어지거나 바뀌는 자원(지워지는 자원은 after가 null이다)
changes(t) := [rc |
	some rc in input.resource_changes
	rc.type == t
	rc.change.after != null
]

# 1. 관리 포트를 전 세계에 열지 않는다. 0.0.0.0/0에는 서비스 443만 열 수 있다
deny contains msg if {
	some rc in changes("cloudstack_firewall")
	some r in rc.change.after.rule
	some cidr in r.cidr_list
	cidr in open_world
	some p in object.get(r, "ports", ["(전체)"])
	p != "443"
	msg := sprintf("%s: %s/%s 포트를 %s에 열었다. SSH·6443 같은 관리 포트는 VPN 대역에만 연다", [rc.address, r.protocol, p, cidr])
}

deny contains msg if {
	some kind in ["cloudstack_firewall", "cloudstack_egress_firewall"]
	some rc in changes(kind)
	some r in rc.change.after.rule
	r.protocol == "all"
	msg := sprintf("%s: 프로토콜 all 규칙은 쓰지 않는다. 필요한 프로토콜·포트만 연다", [rc.address])
}

# 2. 인스턴스 크기 상한(Small·Medium만)
deny contains msg if {
	some rc in changes("cloudstack_instance")
	not rc.change.after.service_offering in allowed_offerings
	msg := sprintf("%s: 오퍼링 %s는 허용 목록 %v에 없다", [rc.address, rc.change.after.service_offering, allowed_offerings])
}

# 3. VM 수 상한(비용 가드)
deny contains msg if {
	n := count(changes("cloudstack_instance"))
	n > max_instances
	msg := sprintf("VM이 %d대다. 상한은 %d대다(SPEC 8장)", [n, max_instances])
}

# 4. 필수 태그
deny contains msg if {
	some rc in changes("cloudstack_instance")
	some tag in required_tags
	not rc.change.after.tags[tag]
	msg := sprintf("%s: 태그 %s가 없다", [rc.address, tag])
}
