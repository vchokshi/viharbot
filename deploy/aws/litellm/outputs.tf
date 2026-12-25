output "alb_dns_name" {
  description = "Target of the litellm CNAME in DigitalOcean DNS"
  value       = aws_lb.main.dns_name
}

output "acm_validation_records" {
  description = "Create these in DigitalOcean DNS so ACM can issue the certificate"
  value = [for o in aws_acm_certificate.litellm.domain_validation_options : {
    name  = o.resource_record_name
    type  = o.resource_record_type
    value = o.resource_record_value
  }]
}
