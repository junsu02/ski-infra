# Policy as Code: 쿠버네티스 매니페스트(kustomize·Helm 렌더링 결과)를 apply 전에 검사한다.
#   scripts/k8s-check.sh 가 렌더링한 뒤 conftest test 로 돌린다.
# 규칙을 고치면 conftest verify -p config/k8s/policy 로 일부러 어긴 입력이 걸리는지 확인한다(k8s_test.rego).
package main

pod_kinds := {"Deployment", "StatefulSet", "DaemonSet", "Job"}

pod_spec := input.spec.template.spec if input.kind in pod_kinds

pod_spec := input.spec.jobTemplate.spec.template.spec if input.kind == "CronJob"

containers contains c if some c in pod_spec.containers

containers contains c if some c in pod_spec.initContainers

obj := sprintf("%s/%s", [input.kind, input.metadata.name])

# 1. 시크릿 값은 저장소에 두지 않는다. Secret은 scripts/k8s-secrets.sh와 오퍼레이터가 클러스터에서 만든다
deny contains msg if {
	input.kind == "Secret"
	msg := sprintf("%s: Secret을 매니페스트에 넣지 않는다(scripts/k8s-secrets.sh가 만든다)", [obj])
}

# 2. 루트로 돌지 않는다(파드 또는 컨테이너에서 runAsNonRoot)
non_root(c) if c.securityContext.runAsNonRoot == true

non_root(c) if {
	pod_spec.securityContext.runAsNonRoot == true
	not c.securityContext.runAsNonRoot == false
}

deny contains msg if {
	some c in containers
	not non_root(c)
	msg := sprintf("%s: 컨테이너 %s에 runAsNonRoot가 없다", [obj, c.name])
}

# 3. 권한 상승·특권 금지, 리눅스 권한(capabilities)은 모두 버린다
deny contains msg if {
	some c in containers
	not c.securityContext.allowPrivilegeEscalation == false
	msg := sprintf("%s: 컨테이너 %s에 allowPrivilegeEscalation: false가 없다", [obj, c.name])
}

deny contains msg if {
	some c in containers
	c.securityContext.privileged == true
	msg := sprintf("%s: 컨테이너 %s가 특권(privileged)으로 돈다", [obj, c.name])
}

deny contains msg if {
	some c in containers
	not "ALL" in object.get(c, ["securityContext", "capabilities", "drop"], [])
	msg := sprintf("%s: 컨테이너 %s가 capabilities를 모두 버리지 않는다(drop: [ALL])", [obj, c.name])
}

# 4. 노드 메모리가 4GB라 컨테이너마다 메모리 상한과 CPU 요청이 있어야 배치·확장을 계산할 수 있다
deny contains msg if {
	some c in containers
	not c.resources.limits.memory
	msg := sprintf("%s: 컨테이너 %s에 메모리 상한(limits.memory)이 없다", [obj, c.name])
}

deny contains msg if {
	some c in containers
	not c.resources.requests.cpu
	msg := sprintf("%s: 컨테이너 %s에 CPU 요청(requests.cpu)이 없다", [obj, c.name])
}

# 5. 이미지는 태그나 다이제스트로 고정한다(latest·태그 없음 금지)
image_pinned(img) if contains(img, "@sha256:")

image_pinned(img) if {
	parts := split(img, "/")
	last := parts[count(parts) - 1]
	contains(last, ":")
	not endswith(last, ":latest")
}

deny contains msg if {
	some c in containers
	not image_pinned(c.image)
	msg := sprintf("%s: 컨테이너 %s의 이미지 %s가 태그로 고정되어 있지 않다", [obj, c.name, c.image])
}

# 6. 노드의 네임스페이스·파일 시스템을 쓰지 않는다
deny contains msg if {
	some f in ["hostNetwork", "hostPID", "hostIPC"]
	pod_spec[f] == true
	msg := sprintf("%s: %s를 쓴다", [obj, f])
}

deny contains msg if {
	some v in pod_spec.volumes
	v.hostPath
	msg := sprintf("%s: hostPath 볼륨 %s를 쓴다(PVC나 emptyDir를 쓴다)", [obj, v.name])
}

# 7. 바깥에서 들어오는 길은 ingress(443) 하나다. NodePort·LoadBalancer 서비스를 만들지 않는다
deny contains msg if {
	input.kind == "Service"
	input.spec.type in {"NodePort", "LoadBalancer"}
	msg := sprintf("%s: %s 서비스는 쓰지 않는다. ingress로만 연다", [obj, input.spec.type])
}

# 8. ingress는 TLS(websecure)로만 연다
deny contains msg if {
	input.kind == "Ingress"
	not input.metadata.annotations["traefik.ingress.kubernetes.io/router.tls"] == "true"
	msg := sprintf("%s: TLS(router.tls: \"true\")가 없다", [obj])
}

# 9. 서비스 네임스페이스는 Pod Security restricted로 집행한다.
#    예외는 monitoring 하나: node-exporter가 노드 지표를 읽으려면 호스트 네트워크·PID·경로가 필요하다.
#    예외 네임스페이스도 이유(주석 ski-infra/psa-reason)를 적고 restricted 위반을 경고로 남겨야 한다.
deny contains msg if {
	input.kind == "Namespace"
	not psa_ok
	msg := sprintf("%s: pod-security.kubernetes.io/enforce가 restricted가 아니다(예외는 monitoring + 이유 + warn restricted)", [obj])
}

psa_ok if input.metadata.labels["pod-security.kubernetes.io/enforce"] == "restricted"

psa_ok if {
	input.metadata.name == "monitoring"
	input.metadata.labels["pod-security.kubernetes.io/enforce"] == "privileged"
	input.metadata.labels["pod-security.kubernetes.io/warn"] == "restricted"
	input.metadata.annotations["ski-infra/psa-reason"] != ""
}

# 10. 쿠버네티스 API를 쓰지 않는 파드는 API 토큰을 받지 않는다(경고)
warn contains msg if {
	input.kind in pod_kinds
	not pod_spec.automountServiceAccountToken == false
	msg := sprintf("%s: automountServiceAccountToken: false가 없다(서비스 계정 쪽에서 껐는지 확인)", [obj])
}
