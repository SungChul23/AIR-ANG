terraform {
  required_version = ">= 1.11"

  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    random  = { source = "hashicorp/random", version = "~> 3.6" }
    archive = { source = "hashicorp/archive", version = "~> 2.6" }
  }

  # 상태 버킷은 더그아웃이 쓰는 것을 함께 쓰고 키만 나눈다: terraform init -backend-config=backend.hcl
  backend "s3" {
    key          = "airang-replay/terraform.tfstate"
    region       = "ap-northeast-2"
    use_lockfile = true
    encrypt      = true
  }
}

provider "aws" {
  region = "ap-northeast-2"
  default_tags { tags = local.tags }
}

# CloudFront에 붙는 인증서, WAF, 요금제는 버지니아 북부에만 만들 수 있다
provider "aws" {
  alias  = "use1"
  region = "us-east-1"
  default_tags { tags = local.tags }
}

locals {
  name = "airang-replay"
  tags = { Project = "airang-replay", ManagedBy = "terraform" }
}

data "aws_caller_identity" "me" {}

# 아리랑 팀이 쓰던 계정이 아니라 개인 계정에만 만든다
check "account" {
  assert {
    condition     = data.aws_caller_identity.me.account_id != "952900391026"
    error_message = "팀 계정입니다. 개인 계정 프로필로 다시 실행하세요."
  }
}
