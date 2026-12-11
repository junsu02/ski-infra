# conftest verify -p config/k8s/policy
# 지금 매니페스트와 같은 모양은 통과하고, 규칙마다 일부러 어긴 입력은 걸리는지 본다.
package main

good_container := {
	"name": "api",
	"image": "ghcr.io/junsu02/ski-infra-api:0.1.0",
	"resources": {"requests": {"cpu": "250m"}, "limits": {"memory": "768Mi"}},
	"securityContext": {"allowPrivilegeEscalation": false, "capabilities": {"drop": ["ALL"]}},
}

# object.union은 안쪽 객체까지 합치므로 필드를 통째로 바꿀 때는 이것을 쓴다
set_field(c, key, value) := json.patch(c, [{"op": "add", "path": sprintf("/%s", [key]), "value": value}])

deployment(c, extra) := {
	"kind": "Deployment",
	"metadata": {"name": "ski-api"},
	"spec": {"template": {"spec": object.union({
		"automountServiceAccountToken": false,
		"securityContext": {"runAsNonRoot": true},
		"containers": [c],
	}, extra)}},
}

test_good_deployment_passes if {
	count(deny) == 0 with input as deployment(good_container, {})
	count(warn) == 0 with input as deployment(good_container, {})
}

test_secret_denied if {
	count(deny) == 1 with input as {"kind": "Secret", "metadata": {"name": "x"}}
}

test_root_denied if {
	d := json.patch(deployment(good_container, {}), [{"op": "remove", "path": "/spec/template/spec/securityContext"}])
	count(deny) == 1 with input as d
}

test_container_can_override_root if {
	c := object.union(good_container, {"securityContext": {"runAsNonRoot": false, "allowPrivilegeEscalation": false, "capabilities": {"drop": ["ALL"]}}})
	count(deny) == 1 with input as deployment(c, {})
}

test_privilege_escalation_denied if {
	c := set_field(good_container, "securityContext", {"capabilities": {"drop": ["ALL"]}})
	count(deny) == 1 with input as deployment(c, {})
}

test_privileged_denied if {
	c := object.union(good_container, {"securityContext": {"privileged": true, "allowPrivilegeEscalation": false, "capabilities": {"drop": ["ALL"]}}})
	count(deny) == 1 with input as deployment(c, {})
}

test_capabilities_denied if {
	c := set_field(good_container, "securityContext", {"allowPrivilegeEscalation": false})
	count(deny) == 1 with input as deployment(c, {})
}

test_resources_denied if {
	c := set_field(good_container, "resources", {})
	count(deny) == 2 with input as deployment(c, {})
}

test_latest_and_untagged_denied if {
	count(deny) == 1 with input as deployment(object.union(good_container, {"image": "nginx:latest"}), {})
	count(deny) == 1 with input as deployment(object.union(good_container, {"image": "ghcr.io/x/y"}), {})
	count(deny) == 1 with input as deployment(object.union(good_container, {"image": "localhost:5000/y"}), {})
	count(deny) == 0 with input as deployment(object.union(good_container, {"image": "y@sha256:abc"}), {})
}

test_host_access_denied if {
	count(deny) == 1 with input as deployment(good_container, {"hostNetwork": true})
	count(deny) == 1 with input as deployment(good_container, {"volumes": [{"name": "d", "hostPath": {"path": "/"}}]})
}

test_init_containers_checked if {
	count(deny) == 1 with input as deployment(good_container, {"initContainers": [object.union(good_container, {"name": "init", "image": "busybox"})]})
}

test_nodeport_denied if {
	count(deny) == 1 with input as {"kind": "Service", "metadata": {"name": "s"}, "spec": {"type": "NodePort"}}
	count(deny) == 0 with input as {"kind": "Service", "metadata": {"name": "s"}, "spec": {"type": "ClusterIP"}}
}

test_ingress_tls if {
	count(deny) == 1 with input as {"kind": "Ingress", "metadata": {"name": "i", "annotations": {}}}
	count(deny) == 0 with input as {"kind": "Ingress", "metadata": {"name": "i", "annotations": {"traefik.ingress.kubernetes.io/router.tls": "true"}}}
}

test_namespace_pss if {
	count(deny) == 1 with input as {"kind": "Namespace", "metadata": {"name": "ski", "labels": {}}}
	count(deny) == 0 with input as {"kind": "Namespace", "metadata": {"name": "ski", "labels": {"pod-security.kubernetes.io/enforce": "restricted"}}}
}

test_monitoring_psa_exception if {
	labels := {"pod-security.kubernetes.io/enforce": "privileged", "pod-security.kubernetes.io/warn": "restricted"}
	reason := {"ski-infra/psa-reason": "node-exporter"}
	count(deny) == 0 with input as {"kind": "Namespace", "metadata": {"name": "monitoring", "labels": labels, "annotations": reason}}
	count(deny) == 1 with input as {"kind": "Namespace", "metadata": {"name": "monitoring", "labels": labels}}
	count(deny) == 1 with input as {"kind": "Namespace", "metadata": {"name": "ski", "labels": labels, "annotations": reason}}
}

test_token_warned if {
	d := json.patch(deployment(good_container, {}), [{"op": "remove", "path": "/spec/template/spec/automountServiceAccountToken"}])
	count(warn) == 1 with input as d
}
