resource "random_password" "origin" {
  length  = 40
  special = false
}

# 질문 한도와, 폼을 채우기를 기다리는 질문만 잠깐 둔다
resource "aws_dynamodb_table" "main" {
  name         = local.name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"

  attribute {
    name = "pk"
    type = "S"
  }

  ttl {
    attribute_name = "ttl"
    enabled        = true
  }
}

# 챗봇 DB. 화면 버킷과 나눠 두어 CloudFront로는 내려받을 수 없다
resource "aws_s3_bucket" "data" {
  bucket = "${local.name}-data-${data.aws_caller_identity.me.account_id}"
}

resource "aws_s3_bucket_public_access_block" "data" {
  bucket                  = aws_s3_bucket.data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_object" "db" {
  bucket = aws_s3_bucket.data.id
  key    = "airang-${filemd5(var.db_file)}.duckdb" # 내용이 바뀌면 이름이 바뀌고 Lambda도 새로 받는다
  source = var.db_file
}

data "archive_file" "api" {
  type        = "zip"
  source_dir  = "${path.module}/../.build/lambda"
  output_path = "${path.module}/.build/api.zip"
}

data "aws_iam_policy_document" "assume_lambda" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "api" {
  name               = "${local.name}-api"
  assume_role_policy = data.aws_iam_policy_document.assume_lambda.json
}

data "aws_iam_policy_document" "api" {
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }
  statement {
    actions   = ["dynamodb:UpdateItem", "dynamodb:PutItem", "dynamodb:DeleteItem"]
    resources = [aws_dynamodb_table.main.arn]
  }
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/*"]
  }
  # global 프로필은 여러 리전의 같은 모델로 보내므로 프로필과 모델을 둘 다 허용해야 한다
  statement {
    actions = ["bedrock:InvokeModel"]
    resources = [
      "arn:aws:bedrock:ap-northeast-2:${data.aws_caller_identity.me.account_id}:inference-profile/${var.model_id}",
      "arn:aws:bedrock:*::foundation-model/${replace(var.model_id, "/^(global|apac)\\./", "")}",
      "arn:aws:bedrock:::foundation-model/${replace(var.model_id, "/^(global|apac)\\./", "")}",
    ]
  }
}

resource "aws_iam_role_policy" "api" {
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.name}-api"
  retention_in_days = 14
}

resource "aws_lambda_function" "api" {
  function_name    = "${local.name}-api"
  role             = aws_iam_role.api.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "lambda_app.handler"
  filename         = data.archive_file.api.output_path
  source_code_hash = data.archive_file.api.output_base64sha256
  memory_size      = 2048
  timeout          = 29

  ephemeral_storage {
    size = 1024
  }

  environment {
    variables = {
      TABLE_NAME     = aws_dynamodb_table.main.name
      DATA_BUCKET    = aws_s3_bucket.data.id
      DB_KEY         = aws_s3_object.db.key
      AGENT_MODEL_ID = var.model_id
      CAP_PER_DAY    = var.cap_per_day
      CAP_PER_IP     = var.cap_per_ip
      ORIGIN_SECRET  = random_password.origin.result
    }
  }

  depends_on = [aws_cloudwatch_log_group.api, aws_iam_role_policy.api]
}

resource "aws_apigatewayv2_api" "api" {
  name          = "${local.name}-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
}

locals {
  ai_routes = ["POST /agent/ask", "POST /agent/report/ai"]
}

resource "aws_apigatewayv2_route" "api" {
  for_each  = toset(concat(local.ai_routes, ["ANY /agent/{proxy+}"]))
  api_id    = aws_apigatewayv2_api.api.id
  route_key = each.key
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

resource "aws_apigatewayv2_stage" "api" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_rate_limit  = 10
    throttling_burst_limit = 20
  }

  # AI를 부르는 경로는 더 좁게 막는다
  dynamic "route_settings" {
    for_each = toset(local.ai_routes)
    content {
      route_key              = route_settings.value
      throttling_rate_limit  = 1
      throttling_burst_limit = 5
    }
  }

  depends_on = [aws_apigatewayv2_route.api]
}

resource "aws_lambda_permission" "api" {
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.api.execution_arn}/*/*"
}
