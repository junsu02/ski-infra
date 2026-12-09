#!/usr/bin/env bash
# Terraform 통과 조건(CLAUDE.md)을 한 번에 돌린다. 인프라를 바꾸지 않는다(apply 없음).
#   scripts/tf-check.sh          # 정적 검사: fmt, validate, tflint, trivy, checkov, 정책 단위 시험
#   scripts/tf-check.sh plan     # + plan을 떠서 정책 검사(키·VPN 필요: TF_VAR_api_key 등)
# plan 파일(tfplan)과 plan.json에는 변수 값이 들어갈 수 있어 git이 무시하고, 끝나면 지운다.
set -euo pipefail
cd "$(dirname "$0")/../terraform"

step() { printf '\n== %s\n' "$*"; }

step "terraform fmt (걸린 파일 이름만 보인다. 고칠 때는 terraform fmt -recursive)"
# -diff는 쓰지 않는다: terraform.tfvars도 검사 대상이라 그 내용이 화면에 찍힌다
terraform fmt -check -recursive

step "terraform validate"
terraform init -backend=false -input=false >/dev/null
terraform validate

step "tflint (terraform 규칙 전부)"
tflint --format compact

step "trivy config"
trivy config --quiet --exit-code 1 --skip-dirs .terraform .

step "checkov (bridgecrew/checkov 3.4.14, cloudstack 규칙이 없어 대상 자원이 0개로 나온다)"
docker run --rm -v "$PWD":/tf:ro bridgecrew/checkov:3.4.14 -d /tf --framework terraform secrets \
  --skip-path .terraform --compact --quiet

step "정책 단위 시험 (conftest verify)"
conftest verify -p policy

if [[ "${1:-}" == "plan" ]]; then
  step "terraform plan → 정책 검사 (conftest test)"
  trap 'rm -f tfplan plan.json' EXIT
  terraform plan -input=false -out tfplan >/dev/null
  terraform show -json tfplan > plan.json
  conftest test plan.json -p policy
fi

printf '\n모든 검사를 통과했다.\n'
