#!/usr/bin/env bash
# 쿠버네티스 배포의 통과 조건을 한 번에 돌린다. 클러스터에 접속하지 않는다(apply·dry-run 없음).
#   scripts/k8s-check.sh
# 렌더링: kustomize(config/k8s/base·keda·monitoring), Job(config/k8s/jobs), k3s 설정(config/k8s/system), Helm 차트 4개(config/k8s/helm 값 적용)
# 검사:   kubeconform(스키마) → kube-linter → trivy config → checkov → conftest(정책, 단위 시험 포함)
# kube-linter·checkov·trivy는 우리가 쓴 매니페스트와 SeaweedFS(같은 네임스페이스, 값으로 보안 설정을 바꿈)만 본다.
# 오퍼레이터·관측 차트(CloudNativePG·KEDA·kube-prometheus-stack)는 스키마만 본다: 그 파드는 각자 네임스페이스에서 차트 기본 보안 설정으로 돈다.
set -euo pipefail
cd "$(dirname "$0")/.."

CNPG_CHART=0.30.0
KEDA_CHART=2.21.1
SEAWEEDFS_CHART=4.56.0
MONITORING_CHART=96.0.0
KUBECONFORM=ghcr.io/yannh/kubeconform:v0.8.0
KUBE_LINTER=stackrox/kube-linter:v0.8.3
CHECKOV=bridgecrew/checkov:3.4.14

OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
step() { printf '\n== %s\n' "$*"; }

step "렌더링"
helm repo add cnpg https://cloudnative-pg.github.io/charts --force-update >/dev/null
helm repo add kedacore https://kedacore.github.io/charts --force-update >/dev/null
helm repo add seaweedfs https://seaweedfs.github.io/seaweedfs/helm --force-update >/dev/null
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts --force-update >/dev/null
helm repo update cnpg kedacore seaweedfs prometheus-community >/dev/null
mkdir -p "$OUT/ours" "$OUT/charts"
kubectl kustomize config/k8s/base > "$OUT/ours/base.yaml"
kubectl kustomize config/k8s/keda > "$OUT/ours/keda.yaml"
kubectl kustomize config/k8s/monitoring > "$OUT/ours/monitoring.yaml"
cp config/k8s/jobs/*.yaml config/k8s/system/*.yaml "$OUT/ours/"
helm template seaweedfs seaweedfs/seaweedfs --version "$SEAWEEDFS_CHART" -n ski \
  -f config/k8s/helm/seaweedfs-values.yaml > "$OUT/ours/seaweedfs.yaml"
helm template cnpg cnpg/cloudnative-pg --version "$CNPG_CHART" -n cnpg-system \
  -f config/k8s/helm/cnpg-values.yaml > "$OUT/charts/cnpg.yaml"
helm template keda kedacore/keda --version "$KEDA_CHART" -n keda \
  -f config/k8s/helm/keda-values.yaml > "$OUT/charts/keda.yaml"
helm template kps prometheus-community/kube-prometheus-stack --version "$MONITORING_CHART" -n monitoring \
  --include-crds -f config/k8s/helm/monitoring-values.yaml > "$OUT/charts/monitoring.yaml"
ls "$OUT"/ours "$OUT"/charts

step "kubeconform (쿠버네티스 스키마 + 고정한 차트의 CRD에서 뽑은 스키마. Traefik CRD는 k3s에 들어 있어 공개 카탈로그로 본다)"
# CRD를 YAML에서 JSON 스키마로 바꾸는 데 파이썬 yaml이 필요해서, 이미 쓰는 checkov 이미지의 파이썬을 빌린다
docker run --rm --entrypoint python -v "$OUT":/m -v "$PWD/scripts/crd2schema.py":/crd2schema.py:ro "$CHECKOV" \
  /crd2schema.py /m/schemas /m/charts/cnpg.yaml /m/charts/keda.yaml /m/charts/monitoring.yaml
# CRD 정의 자체는 차트가 가져오는 것이라 건너뛴다(그 정의로 우리 리소스를 검사한다)
docker run --rm -v "$OUT":/m:ro "$KUBECONFORM" -strict -summary -skip CustomResourceDefinition \
  -schema-location default \
  -schema-location '/m/schemas/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json' \
  -schema-location 'https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json' \
  /m/ours /m/charts

step "kube-linter (기본 규칙, 예외는 config/k8s/.kube-linter.yaml에 이유와 함께)"
docker run --rm -v "$OUT":/m:ro -v "$PWD/config/k8s/.kube-linter.yaml":/cfg.yaml:ro "$KUBE_LINTER" \
  lint --config /cfg.yaml /m/ours

step "trivy config (쿠버네티스 설정 오류, HIGH 이상이면 실패)"
trivy config --quiet --exit-code 1 --severity HIGH,CRITICAL "$OUT/ours"

step "checkov (kubernetes, 예외는 config/k8s/.checkov.yaml에 이유와 함께)"
docker run --rm -v "$OUT":/m:ro -v "$PWD/config/k8s/.checkov.yaml":/cfg.yaml:ro "$CHECKOV" \
  --config-file /cfg.yaml -d /m/ours --framework kubernetes --compact --quiet

step "정책 단위 시험 (conftest verify)"
conftest verify -p config/k8s/policy

step "정책 검사 (conftest test)"
conftest test -p config/k8s/policy "$OUT"/ours/*.yaml

printf '\n모든 검사를 통과했다.\n'
