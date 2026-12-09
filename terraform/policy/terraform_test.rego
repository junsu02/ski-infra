# conftest verify -p policy
# 지금 코드와 같은 모양의 plan은 통과하고, 규칙마다 일부러 어긴 plan은 걸리는지 본다.
package main

fw(rules) := {"address": "cloudstack_firewall.admin", "type": "cloudstack_firewall", "change": {"actions": ["create"], "after": {"rule": rules}}}

egress(rules) := {"address": "cloudstack_egress_firewall.egress", "type": "cloudstack_egress_firewall", "change": {"actions": ["create"], "after": {"rule": rules}}}

vm(name, offering, tags) := {"address": sprintf("cloudstack_instance.%s", [name]), "type": "cloudstack_instance", "change": {"actions": ["create"], "after": {"service_offering": offering, "tags": tags}}}

ok_tags := {"project": "ski-infra", "role": "app", "managed-by": "terraform"}

good_plan := {"resource_changes": [
	fw([
		{"cidr_list": ["10.8.0.0/24"], "protocol": "tcp", "ports": ["6443"]},
		{"cidr_list": ["10.8.0.0/24"], "protocol": "tcp", "ports": ["2201", "2202"]},
		{"cidr_list": ["10.8.0.0/24"], "protocol": "tcp", "ports": ["443"]},
	]),
	egress([
		{"cidr_list": ["192.168.50.0/24"], "protocol": "tcp", "ports": ["80", "443"]},
		{"cidr_list": ["192.168.50.0/24"], "protocol": "udp", "ports": ["53", "123"]},
	]),
	vm("app[0]", "Medium", ok_tags),
	vm("worker[0]", "Medium", object.union(ok_tags, {"role": "worker"})),
]}

test_current_shape_passes if {
	count(deny) == 0 with input as good_plan
}

test_ssh_open_to_world_denied if {
	bad := {"resource_changes": [fw([{"cidr_list": ["0.0.0.0/0"], "protocol": "tcp", "ports": ["2201"]}])]}
	count(deny) == 1 with input as bad
}

test_https_open_to_world_allowed if {
	plan := {"resource_changes": [fw([{"cidr_list": ["0.0.0.0/0"], "protocol": "tcp", "ports": ["443"]}])]}
	count(deny) == 0 with input as plan
}

test_protocol_all_denied if {
	bad := {"resource_changes": [egress([{"cidr_list": ["192.168.50.0/24"], "protocol": "all"}])]}
	count(deny) == 1 with input as bad
}

test_large_offering_denied if {
	bad := {"resource_changes": [vm("app[0]", "XLarge", ok_tags)]}
	count(deny) == 1 with input as bad
}

test_too_many_vms_denied if {
	bad := {"resource_changes": [vm(sprintf("worker[%d]", [i]), "Medium", ok_tags) | some i in numbers.range(0, 10)]}
	count(deny) == 1 with input as bad
}

test_missing_tag_denied if {
	bad := {"resource_changes": [vm("app[0]", "Medium", {"project": "ski-infra"})]}
	count(deny) == 1 with input as bad
}

test_deleted_resources_ignored if {
	gone := {"resource_changes": [{"address": "cloudstack_instance.old", "type": "cloudstack_instance", "change": {"actions": ["delete"], "after": null}}]}
	count(deny) == 0 with input as gone
}
