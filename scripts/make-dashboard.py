#!/usr/bin/env python3
"""Grafana 대시보드 ConfigMap(config/k8s/monitoring/dashboard.yaml)을 만든다. 패널을 바꾸면 이 파일을 고치고 다시 돌린다.
    python3 scripts/make-dashboard.py
"""
import json
import pathlib

DS = {"type": "prometheus", "uid": "prometheus"}  # kube-prometheus-stack이 만드는 데이터 소스
API = 'service=~"ski-ski-api-.*"'

PANELS = [
    # (제목, 단위, [(PromQL, 범례)])
    ("입구 → API 요청 수(초당, 응답 코드별)", "reqps",
     [(f'sum by (code) (rate(traefik_service_requests_total{{{API}}}[1m]))', "{{code}}")]),
    ("입구에서 잰 API 지연 (SLO p95 300ms)", "s",
     [(f'histogram_quantile(0.95, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{{{API}}}[1m])))', "p95"),
      (f'histogram_quantile(0.50, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{{{API}}}[1m])))', "p50")]),
    ("API 파드 수 (HPA)", "short",
     [('kube_horizontalpodautoscaler_status_current_replicas{namespace="ski", horizontalpodautoscaler="ski-api"}', "현재"),
      ('kube_horizontalpodautoscaler_status_desired_replicas{namespace="ski", horizontalpodautoscaler="ski-api"}', "원하는 수")]),
    ("API 파드 CPU (코어)", "short",
     [('sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="ski", pod=~"ski-api-.*", container!=""}[1m]))', "{{pod}}")]),
    ("작업 상태별 개수 (대기열)", "short",
     [('max by (status) (ski_jobs)', "{{status}}")]),
    ("워커 (살아 있음 / 처리 중)", "short",
     [('count(up{namespace="ski", pod=~"ski-worker-.*"} == 1)', "살아 있음"),
      ('sum(worker_busy)', "처리 중")]),
    ("단계별 처리 시간 p95 (30분)", "s",
     [('histogram_quantile(0.95, sum by (le, stage) (rate(worker_stage_seconds_bucket[30m])))', "{{stage}}")]),
    ("끝낸 작업 (15분, 결과별)", "short",
     [('sum by (result) (increase(worker_jobs_total[15m]))', "{{result}}")]),
    ("노드 메모리 사용률", "percentunit",
     [('1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes', "{{instance}}")]),
    ("노드 CPU 사용률", "percentunit",
     [('1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[1m]))', "{{instance}}")]),
    ("DB 복제 지연 (RPO 목표 60초)", "s",
     [('max by (pod) (cnpg_pg_replication_lag{namespace="ski"})', "{{pod}}")]),
    ("DB 연결 수", "short",
     [('sum by (pod) (cnpg_backends_total{namespace="ski"})', "{{pod}}")]),
]


def panel(i, title, unit, targets):
    return {
        "id": i + 1, "type": "timeseries", "title": title, "datasource": DS,
        "gridPos": {"h": 8, "w": 12, "x": (i % 2) * 12, "y": (i // 2) * 8},
        "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
        "options": {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}},
        "targets": [{"refId": chr(65 + j), "datasource": DS, "expr": e, "legendFormat": l} for j, (e, l) in enumerate(targets)],
    }


dashboard = {
    "uid": "ski-overview", "title": "ski 서비스 한눈에", "schemaVersion": 41, "version": 1,
    "time": {"from": "now-1h", "to": "now"}, "refresh": "10s", "tags": ["ski"],
    "panels": [panel(i, *p) for i, p in enumerate(PANELS)],
}

body = json.dumps(dashboard, ensure_ascii=False, indent=1)
out = pathlib.Path(__file__).resolve().parent.parent / "config/k8s/monitoring/dashboard.yaml"
out.write_text(
    "# scripts/make-dashboard.py가 만든다. 직접 고치지 않는다.\n"
    "# Grafana 사이드카가 레이블 grafana_dashboard=1인 ConfigMap을 읽어 대시보드로 넣는다.\n"
    "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: ski-dashboard\n  namespace: monitoring\n"
    "  labels:\n    grafana_dashboard: \"1\"\ndata:\n  ski-overview.json: |\n"
    + "".join(f"    {line}\n" for line in body.splitlines()),
    encoding="utf-8",
)
print(out)
