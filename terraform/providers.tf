# 키는 코드에 적지 않는다. TF_VAR_api_key·TF_VAR_secret_key 환경 변수로 받는다(README).
provider "cloudstack" {
  api_url    = var.api_url
  api_key    = var.api_key
  secret_key = var.secret_key
}
