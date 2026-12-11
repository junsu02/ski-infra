#!/bin/sh
# 부하 시험 동안 10초마다 HPA·api 파드·앱 노드 자원을 남긴다. KUBECONFIG가 정해져 있어야 한다.
#   tests/load/watch.sh tests/load/<날짜>-cluster.txt   (멈출 때 Ctrl-C)
set -u
out=$1
while :; do
  {
    echo "== $(date +%H:%M:%S)"
    kubectl -n ski get hpa ski-api --no-headers
    kubectl -n ski top pods -l app.kubernetes.io/name=ski-api --no-headers
    kubectl -n ski top pods -l cnpg.io/cluster=ski-db --no-headers
    kubectl -n kube-system top pods -l app.kubernetes.io/name=traefik --no-headers
    kubectl top nodes --no-headers | grep app
  } >> "$out" 2>&1
  sleep 10
done
