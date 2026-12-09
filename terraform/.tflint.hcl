# tflint 설정. cloudstack용 규칙 플러그인은 없어서 Terraform 언어 규칙(번들)만 전부 켠다.
config {
  call_module_type = "none"
}

plugin "terraform" {
  enabled = true
  preset  = "all"
}
