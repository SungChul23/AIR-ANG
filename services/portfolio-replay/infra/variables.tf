variable "domain" {
  type    = string
  default = "smokestack-guard.store"
}

variable "connect_domain" {
  description = "false면 CloudFront 임시 주소로만 열린다. 네임서버를 바꾸고 확인이 끝나면 true로 바꿔 도메인을 연결한다."
  type        = bool
  default     = true
}

variable "model_id" {
  description = "Haiku 5.5(global.anthropic.claude-haiku-5-5)는 이 계정에서 AWS 영업팀 승인이 있어야 열린다. 열리면 이 값만 바꾼다."
  type        = string
  default     = "global.amazon.nova-2-lite-v1:0"
}

variable "cap_per_day" {
  description = "하루에 AI가 답하는 질문 수(전체)"
  type        = number
  default     = 200
}

variable "cap_per_ip" {
  description = "하루에 한 IP가 쓸 수 있는 질문 수"
  type        = number
  default     = 30
}

variable "db_file" {
  description = "build_data.py가 만든 챗봇 DB. 실제 사업장 이름이 들어 있어 깃에 올리지 않는다."
  type        = string
  default     = "../.build/data/agent/airang.duckdb"
}
