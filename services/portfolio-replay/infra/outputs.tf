output "url" {
  value = var.connect_domain ? "https://${var.domain}" : "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "site_bucket" {
  value = aws_s3_bucket.site.bucket
}

output "distribution_id" {
  value = aws_cloudfront_distribution.site.id
}

output "name_servers" {
  description = "도메인 업체(카페24) 설정에 입력할 네임서버"
  value       = aws_route53_zone.main.name_servers
}
