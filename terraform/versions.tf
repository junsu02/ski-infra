terraform {
  required_version = ">= 1.6"

  required_providers {
    # W9 실습과 같은 버전으로 고정한다. 0.6 이상은 이 환경에서 검증하지 않았다.
    cloudstack = {
      source  = "cloudstack/cloudstack"
      version = "~> 0.5.0"
    }
  }
}
