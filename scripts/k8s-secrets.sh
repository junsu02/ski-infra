#!/usr/bin/env bash
# 클러스터에 Secret·ConfigMap을 만든다. 사람이 실행한다(값이 저장소·AI 대화·화면에 나오지 않는다).
#   scripts/k8s-secrets.sh
# 쓰는 kubeconfig: KUBECONFIG(예: ~/.kube/ski-infra.yaml). 네임스페이스 ski가 먼저 있어야 한다.
#
# 만드는 것 (이미 있으면 건드리지 않는다. 다시 만들려면 해당 Secret을 지우고 돌린다)
#   ConfigMap ski-site      public-url: 브라우저가 여는 서비스 주소(https://…). PUBLIC_URL이 없으면 terraform output service_url
#   Secret ski-s3-app       access-key·secret-key: 앱 계정의 S3 키(무작위로 만든다)
#   Secret ski-s3-config    seaweedfs_s3_config: 위 키로 만든 SeaweedFS 계정 설정(ski 버킷 읽기·쓰기·목록만)
#   Secret ski-llm          api-key: 학교 LLM 키. LLM_API_KEY가 있을 때만(없으면 코치 단계를 건너뛴다)
#   Secret ghcr-pull        GHCR 이미지 받기. GHCR_USER·GHCR_TOKEN(read:packages)이 있을 때만(패키지가 비공개일 때 필요)
#   Secret grafana-admin    (네임스페이스 monitoring) Grafana 관리자 계정. 네임스페이스가 있을 때만, 비밀번호는 무작위
# DB 계정(ski-db-app, ski-db-seaweedfs-password)은 CloudNativePG가 만든다.
set -euo pipefail
cd "$(dirname "$0")/.."

NS=ski
umask 077
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

k() { kubectl -n "$NS" "$@"; }
exists() { k get "$1" "$2" >/dev/null 2>&1; }
apply() { kubectl apply -f - >/dev/null; }

echo "클러스터: $(kubectl config current-context)"
kubectl get namespace "$NS" >/dev/null 2>&1 || {
  echo "네임스페이스 $NS가 없다. 먼저: kubectl apply -f config/k8s/base/namespace.yaml" >&2
  exit 1
}

# 1. 서비스 주소(비밀이 아니지만 환경마다 다르다. 화면에 찍지 않는다: 캡처에서 IP를 가린다)
if exists configmap ski-site; then
  echo "ConfigMap ski-site: 이미 있다"
else
  url=${PUBLIC_URL:-$(terraform -chdir=terraform output -raw service_url)}
  [[ $url == https://* ]] || { echo "PUBLIC_URL은 https://로 시작해야 한다" >&2; exit 1; }
  k create configmap ski-site --from-literal=public-url="$url" --dry-run=client -o yaml | apply
  echo "ConfigMap ski-site: 만들었다"
fi

# 2. S3 앱 계정. 키는 파일로만 다룬다(명령줄 인자로 넘기면 ps에 보인다)
if exists secret ski-s3-app; then
  echo "Secret ski-s3-app: 이미 있다"
else
  openssl rand -hex 10 | tr -d '\n' > "$TMP/access-key"
  openssl rand -hex 20 | tr -d '\n' > "$TMP/secret-key"
  k create secret generic ski-s3-app --from-file="$TMP/access-key" --from-file="$TMP/secret-key" \
    --dry-run=client -o yaml | apply
  echo "Secret ski-s3-app: 만들었다"
fi

if exists secret ski-s3-config; then
  echo "Secret ski-s3-config: 이미 있다"
else
  # 키는 클러스터에 있는 ski-s3-app에서 다시 읽는다(위에서 방금 만들었든 예전에 만들었든 같은 값)
  k get secret ski-s3-app -o jsonpath='{.data.access-key}' | base64 --decode > "$TMP/ak"
  k get secret ski-s3-app -o jsonpath='{.data.secret-key}' | base64 --decode > "$TMP/sk"
  # config/local/seaweedfs-start.sh와 같은 계정 설정
  printf '{"identities":[{"name":"app","credentials":[{"accessKey":"%s","secretKey":"%s"}],"actions":["Read:ski","Write:ski","List:ski"]}]}' \
    "$(cat "$TMP/ak")" "$(cat "$TMP/sk")" > "$TMP/seaweedfs_s3_config"
  k create secret generic ski-s3-config --from-file="$TMP/seaweedfs_s3_config" --dry-run=client -o yaml | apply
  echo "Secret ski-s3-config: 만들었다"
fi

# 3. 학교 LLM 키(선택). 예: export LLM_API_KEY="$(security find-generic-password -s <키체인 항목> -w)"
if exists secret ski-llm; then
  echo "Secret ski-llm: 이미 있다"
elif [[ -n ${LLM_API_KEY:-} ]]; then
  printf '%s' "$LLM_API_KEY" > "$TMP/api-key"
  k create secret generic ski-llm --from-file="$TMP/api-key" --dry-run=client -o yaml | apply
  echo "Secret ski-llm: 만들었다"
else
  echo "Secret ski-llm: LLM_API_KEY가 없어 건너뛴다(코치 없이 리포트만 낸다)"
fi

# 4. GHCR 이미지 받기(선택)
if exists secret ghcr-pull; then
  echo "Secret ghcr-pull: 이미 있다"
elif [[ -n ${GHCR_USER:-} && -n ${GHCR_TOKEN:-} ]]; then
  printf '{"auths":{"ghcr.io":{"auth":"%s"}}}' "$(printf '%s:%s' "$GHCR_USER" "$GHCR_TOKEN" | base64 | tr -d '\n')" \
    > "$TMP/.dockerconfigjson"
  k create secret generic ghcr-pull --type=kubernetes.io/dockerconfigjson \
    --from-file=.dockerconfigjson="$TMP/.dockerconfigjson" --dry-run=client -o yaml | apply
  echo "Secret ghcr-pull: 만들었다"
else
  echo "Secret ghcr-pull: GHCR_USER·GHCR_TOKEN이 없어 건너뛴다(공개 패키지면 필요 없다)"
fi
# 5. Grafana 관리자 계정(관측, 네임스페이스 monitoring이 있을 때만). 비밀번호는 무작위로 만들고 화면에 찍지 않는다.
#    로그인할 때: kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 --decode | pbcopy
if ! kubectl get namespace monitoring >/dev/null 2>&1; then
  echo "Secret grafana-admin: 네임스페이스 monitoring이 없어 건너뛴다"
elif kubectl -n monitoring get secret grafana-admin >/dev/null 2>&1; then
  echo "Secret grafana-admin: 이미 있다"
else
  printf 'admin' > "$TMP/admin-user"
  openssl rand -base64 24 | tr -d '\n/+=' > "$TMP/admin-password"
  kubectl -n monitoring create secret generic grafana-admin --from-file="$TMP/admin-user" \
    --from-file="$TMP/admin-password" --dry-run=client -o yaml | apply
  echo "Secret grafana-admin: 만들었다"
fi
