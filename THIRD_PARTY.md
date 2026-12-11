# 오픈소스 목록

이 저장소가 쓰는 오픈소스의 이름·버전·라이선스·출처다. 새로 들이면 같은 커밋에서 이 표에 더한다. 라이선스는 각 저장소의 LICENSE 파일과 패키지 메타데이터로 확인했다(2026-12-04).

수정해서 배포하는 오픈소스는 없다. 모두 수정 없이 라이브러리·컨테이너·도구로 쓴다.

## 분석 워커 (`app/worker`)

| 이름 | 버전 | 라이선스 | 출처 |
|---|---|---|---|
| rtmlib | 0.0.16 | Apache-2.0 | https://github.com/Tau-J/rtmlib |
| ONNX Runtime | 1.32.0 | MIT | https://github.com/microsoft/onnxruntime |
| NumPy | 2.5.5 | BSD-3-Clause (번들 포함 0BSD·MIT·Zlib·CC0-1.0) | https://numpy.org |
| SciPy | 1.18.1 | BSD-3-Clause | https://scipy.org |
| Matplotlib | 3.11.2 | Matplotlib License (PSF 기반, BSD 호환) | https://matplotlib.org |
| OpenCV (opencv-python-headless) | 5.1.0.95 | Apache-2.0 (휠에 FFmpeg LGPL-2.1 포함) | https://github.com/opencv/opencv-python |
| tqdm | 4.67.1 | MPL-2.0 AND MIT | https://github.com/tqdm/tqdm |
| boto3 | 1.44.18 | Apache-2.0 | https://github.com/boto/boto3 |
| psycopg | 3.3.9 | LGPL-3.0 (수정 없이 동적 라이브러리로 사용) | https://github.com/psycopg/psycopg |
| prometheus-client | 0.26.0 | Apache-2.0 AND BSD-2-Clause | https://github.com/prometheus/client_python |
| 나눔글꼴 (Debian `fonts-nanum`) | 데비안 trixie 패키지 | SIL OFL 1.1 | https://packages.debian.org/trixie/fonts-nanum |
| FFmpeg (Debian `ffmpeg`) | 7.1.5 (`7:7.1.5-0+deb13u1`) | GPL-2.0-or-later (libx264 등 GPL 구성 요소를 넣은 데비안 빌드) | https://ffmpeg.org, https://packages.debian.org/trixie/ffmpeg |
| x264 (Debian `libx264-164`) | `2:0.164.3108+git31e19f9-2+b1` | GPL-2.0-or-later | https://www.videolan.org/developers/x264.html |

- FFmpeg는 결과 영상을 H.264로 인코딩할 때 `render.py`가 별도 프로그램으로 실행한다(원본 ski-ai와 같은 방식). 코드에 링크하거나 고치지 않는다. 워커 이미지에 GPL 프로그램이 들어 있으므로, 이미지를 밖에 배포하게 되면 해당 소스(데비안 소스 패키지)를 함께 안내한다.

## 모델 가중치 (이미지 빌드 때 받음)

| 이름 | 라이선스 | 출처 | 비고 |
|---|---|---|---|
| YOLOX-tiny·YOLOX-m (Human-Art 학습), RTMPose-m Halpe26 (ONNX) | Apache-2.0 (OpenMMLab mmpose 배포) | https://github.com/open-mmlab/mmpose | 학습 데이터셋(Human-Art·COCO·Halpe 등)의 이용 조건은 상용화 전에 따로 확인해야 한다 (리포트 9.3) |

## 접수·조회 API (`app/api`)

| 이름 | 버전 | 라이선스 | 출처 |
|---|---|---|---|
| Spring Boot (Spring Framework 7.1.0) | 4.2.0 | Apache-2.0 | https://github.com/spring-projects/spring-boot |
| AWS SDK for Java v2 (S3) | 2.59.16 | Apache-2.0 | https://github.com/aws/aws-sdk-java-v2 |
| PostgreSQL JDBC Driver | 42.7.14 | BSD-2-Clause | https://github.com/pgjdbc/pgjdbc |
| Flyway | 12.11.0 | Apache-2.0 | https://github.com/flyway/flyway |
| Micrometer | 1.18.0 | Apache-2.0 | https://github.com/micrometer-metrics/micrometer |
| Jackson | 3.1.8 | Apache-2.0 | https://github.com/FasterXML/jackson |
| Testcontainers (테스트만) | 2.0.5 | MIT | https://github.com/testcontainers/testcontainers-java |
| Gradle (wrapper) | 9.9.3 | Apache-2.0 | https://gradle.org |

## 화면 (`app/web`)

외부 JS·CSS 라이브러리와 웹 글꼴 없이 직접 작성했다(글꼴은 기기의 시스템 글꼴). nginx 이미지는 아래 표에 있다.

## 실행 환경·저장소 (컨테이너 이미지)

| 이름 | 버전 | 라이선스 | 출처 |
|---|---|---|---|
| Python (`python:3.14-slim-trixie`) | 3.14 | PSF-2.0 (데비안 패키지는 각자) | https://hub.docker.com/_/python |
| Eclipse Temurin (`eclipse-temurin:25-jre`) | 25 | GPL-2.0 with Classpath Exception | https://adoptium.net |
| PostgreSQL (`postgres:18.7-alpine`) | 18.7 | PostgreSQL License | https://www.postgresql.org |
| SeaweedFS (`chrislusf/seaweedfs`) | 4.56 | Apache-2.0 | https://github.com/seaweedfs/seaweedfs |
| nginx (`nginxinc/nginx-unprivileged:1.30.6-alpine`, 화면·입구 `app/web`) | 1.30.6 | BSD-2-Clause (이미지 빌드 파일은 Apache-2.0, 알파인 패키지는 각자) | https://github.com/nginx/nginx, https://github.com/nginxinc/docker-nginx-unprivileged |

## 인프라 (`terraform/`)

| 이름 | 버전 | 라이선스 | 출처 |
|---|---|---|---|
| CloudStack Terraform provider (`cloudstack/cloudstack`) | 0.5.0 | Apache-2.0 | https://github.com/cloudstack/terraform-provider-cloudstack |
| k3s (노드에 cloud-init으로 설치. Traefik·flannel·containerd·CoreDNS·local-path-provisioner·ServiceLB를 함께 넣는다) | v1.36.7+k3s1 | Apache-2.0 (같이 들어가는 Traefik은 MIT, 나머지는 Apache-2.0) | https://github.com/k3s-io/k3s |
| Ubuntu 24.04 (Solid Cloud 템플릿 `Ubuntu_24.04`) | 24.04 | 패키지마다 각자 (Canonical 이미지) | https://ubuntu.com |

## 클러스터 (`config/k8s`)

라이선스는 각 GitHub 저장소의 LICENSE로 확인했다(2026-12-11, `gh api repos/<저장소>/license`). 차트와 이미지는 수정 없이 값 파일만 넣어 쓴다.

| 이름 | 버전 | 라이선스 | 출처 |
|---|---|---|---|
| CloudNativePG (오퍼레이터·Helm 차트 `cnpg/cloudnative-pg`) | 오퍼레이터 1.31.0, 차트 0.30.0 | Apache-2.0 | https://github.com/cloudnative-pg/cloudnative-pg, https://github.com/cloudnative-pg/charts |
| PostgreSQL 이미지 (`ghcr.io/cloudnative-pg/postgresql:18.7-minimal-trixie`) | 18.7 | PostgreSQL License (이미지 빌드 파일은 Apache-2.0, 데비안 패키지는 각자) | https://github.com/cloudnative-pg/postgres-containers |
| KEDA (Helm 차트 `kedacore/keda`) | 2.21.1 | Apache-2.0 | https://github.com/kedacore/keda, https://github.com/kedacore/charts |
| SeaweedFS Helm 차트 (`seaweedfs/seaweedfs`, 이미지는 위 표의 4.56) | 4.56.0 | Apache-2.0 | https://github.com/seaweedfs/seaweedfs/tree/master/k8s/charts/seaweedfs |
| Traefik (k3s 내장 차트 40.1.8, 설정만 덧씌움) | 3.7.19 | MIT | https://github.com/traefik/traefik |
| kube-prometheus-stack (Helm 차트, 관측) | 96.0.0 | Apache-2.0 | https://github.com/prometheus-community/helm-charts |
| Prometheus Operator | v0.95.2 | Apache-2.0 | https://github.com/prometheus-operator/prometheus-operator |
| Prometheus (`quay.io/prometheus/prometheus`) | v3.16.0 | Apache-2.0 | https://github.com/prometheus/prometheus |
| Alertmanager | v0.35.1 | Apache-2.0 | https://github.com/prometheus/alertmanager |
| node-exporter | 1.13.1 | Apache-2.0 | https://github.com/prometheus/node_exporter |
| kube-state-metrics | 2.21.0 | Apache-2.0 | https://github.com/kubernetes/kube-state-metrics |
| Grafana | 13.4.0 | AGPL-3.0 (수정 없이 내부 관측 화면으로만 쓴다. 밖에 서비스로 제공하지 않음) | https://github.com/grafana/grafana |

## CI (`.github/workflows/images.yml`, 커밋 SHA로 고정)

| 이름 | 버전 | 라이선스 | 출처 |
|---|---|---|---|
| actions/checkout | 7.0.1 | MIT | https://github.com/actions/checkout |
| actions/setup-java | 6.3.0 | MIT | https://github.com/actions/setup-java |
| actions/setup-python | 7.1.0 | MIT | https://github.com/actions/setup-python |
| docker/setup-buildx-action | 4.4.1 | Apache-2.0 | https://github.com/docker/setup-buildx-action |
| docker/login-action | 4.8.0 | Apache-2.0 | https://github.com/docker/login-action |
| docker/metadata-action | 6.2.0 | Apache-2.0 | https://github.com/docker/metadata-action |
| docker/build-push-action | 7.4.0 | Apache-2.0 | https://github.com/docker/build-push-action |
| Trivy 이미지 (`aquasec/trivy:0.76.2`) | 0.76.2 | Apache-2.0 | https://github.com/aquasecurity/trivy |

## 개발·검증 도구 (배포물에 넣지 않음)

| 이름 | 버전 | 라이선스 | 출처 |
|---|---|---|---|
| Terraform | 1.16.4 | BUSL-1.1 (자체 인프라 구축에 사용) | https://github.com/hashicorp/terraform |
| TFLint | 0.66.0 | MPL-2.0 | https://github.com/terraform-linters/tflint |
| Trivy | 0.76.2 | Apache-2.0 | https://github.com/aquasecurity/trivy |
| Checkov (`bridgecrew/checkov` Docker 이미지) | 3.4.14 | Apache-2.0 | https://github.com/bridgecrewio/checkov |
| Conftest (OPA 1.21.1 포함) | 0.71.1 | Apache-2.0 | https://github.com/open-policy-agent/conftest |
| Gitleaks | 8.30.1 | MIT | https://github.com/gitleaks/gitleaks |
| k6 | 2.4.0 | AGPL-3.0 (수정 없이 부하 도구로 사용) | https://github.com/grafana/k6 |
| Helm | 4.3.2 | Apache-2.0 | https://github.com/helm/helm |
| kubectl (kustomize 내장) | 1.34.1 | Apache-2.0 | https://github.com/kubernetes/kubectl, https://github.com/kubernetes-sigs/kustomize |
| kubeconform (`ghcr.io/yannh/kubeconform` Docker 이미지) | 0.8.0 | Apache-2.0 | https://github.com/yannh/kubeconform |
| CRDs-catalog (kubeconform이 Traefik CRD 스키마를 내려받는 곳) | main | MIT | https://github.com/datreeio/CRDs-catalog |
| kube-linter (`stackrox/kube-linter` Docker 이미지) | 0.8.3 | Apache-2.0 | https://github.com/stackrox/kube-linter |
| ShellCheck (`koalaman/shellcheck` Docker 이미지) | 0.11.0 | GPL-3.0 (검사 도구로 실행만 함) | https://github.com/koalaman/shellcheck |
| actionlint (`rhysd/actionlint` Docker 이미지) | 1.7.7 | MIT | https://github.com/rhysd/actionlint |
| k3s Docker 이미지 (`rancher/k3s`, 로컬 검증용 임시 클러스터) | v1.36.7-k3s1 | Apache-2.0 | https://github.com/k3s-io/k3s |
| diagrams (구성도, `docs/architecture`) | 0.25.1 | MIT (아이콘은 각 프로젝트의 로고·아이콘) | https://github.com/mingrammer/diagrams |
| Graphviz | 16.1.2 | EPL-1.0 | https://graphviz.org |
