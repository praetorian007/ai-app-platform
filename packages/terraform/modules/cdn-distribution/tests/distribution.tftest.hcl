# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {
  mock_data "aws_cloudfront_cache_policy" {
    defaults = { id = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad" }
  }

  mock_data "aws_cloudfront_origin_request_policy" {
    defaults = { id = "b689b0a8-53d0-40ab-baf2-68738e2966ac" }
  }

  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

variables {
  name                            = "app-dev"
  web_bucket_arn                  = "arn:aws:s3:::app-dev-web-111122223333"
  web_bucket_regional_domain_name = "app-dev-web-111122223333.s3.ap-southeast-2.amazonaws.com"
  load_balancer_arn               = "arn:aws:elasticloadbalancing:ap-southeast-2:111122223333:loadbalancer/app/app-dev-api/0123456789abcdef"
  api_origin_domain_name          = "api.example.com"
  web_acl_arn                     = "arn:aws:wafv2:us-east-1:111122223333:global/webacl/app-dev/0f0e0d0c"
}

run "api_uncached_and_https_only" {
  command = plan

  assert {
    condition     = one([for behaviour in aws_cloudfront_distribution.this.ordered_cache_behavior : behaviour.viewer_protocol_policy if behaviour.path_pattern == "/api/*"]) == "https-only"
    error_message = "The API must be reached over HTTPS only."
  }

  assert {
    condition = (
      data.aws_cloudfront_cache_policy.caching_disabled.name == "Managed-CachingDisabled" &&
      one([for behaviour in aws_cloudfront_distribution.this.ordered_cache_behavior : behaviour.cache_policy_id if behaviour.path_pattern == "/api/*"]) == data.aws_cloudfront_cache_policy.caching_disabled.id
    )
    error_message = "API responses must be neither cached nor shared between requests."
  }

  assert {
    condition = (
      data.aws_cloudfront_origin_request_policy.all_viewer_except_host.name == "Managed-AllViewerExceptHostHeader" &&
      one([for behaviour in aws_cloudfront_distribution.this.ordered_cache_behavior : behaviour.origin_request_policy_id if behaviour.path_pattern == "/api/*"]) == data.aws_cloudfront_origin_request_policy.all_viewer_except_host.id
    )
    error_message = "The API must receive the viewer's headers, cookies and query string."
  }

  assert {
    condition     = aws_cloudfront_vpc_origin.api.vpc_origin_endpoint_config[0].origin_protocol_policy == "https-only"
    error_message = "CloudFront must reach the load balancer over HTTPS."
  }
}

run "pages_routed_and_files_kept_as_uploaded" {
  command = plan

  assert {
    condition     = length(aws_cloudfront_distribution.this.default_cache_behavior[0].function_association) == 1
    error_message = "Single-page routing must run on the web interface's pages."
  }

  assert {
    condition     = alltrue([for behaviour in aws_cloudfront_distribution.this.ordered_cache_behavior : length(behaviour.function_association) == 0])
    error_message = "Single-page routing must not run on the API, so an API error is never replaced."
  }

  assert {
    condition     = [for behaviour in aws_cloudfront_distribution.this.ordered_cache_behavior : behaviour.path_pattern] == ["/api/*"]
    error_message = "The API must be the only behaviour besides the default, so every other address reaches the web interface."
  }

  assert {
    condition     = aws_cloudfront_cache_policy.pages.min_ttl == 0 && aws_cloudfront_cache_policy.pages.default_ttl == 0 && aws_cloudfront_cache_policy.pages.max_ttl == 31536000
    error_message = "Each file of the web build must be kept for the max-age it was uploaded with, up to a year, and revalidated without one."
  }
}

run "strict_response_headers" {
  command = plan

  assert {
    condition     = strcontains(aws_cloudfront_response_headers_policy.security.security_headers_config[0].content_security_policy[0].content_security_policy, "script-src 'self'")
    error_message = "Scripts must come only from the application's own origin."
  }

  assert {
    condition     = aws_cloudfront_response_headers_policy.security.security_headers_config[0].frame_options[0].frame_option == "DENY"
    error_message = "The application must not be framed."
  }
}

run "viewers_need_tls_1_2_or_later_with_a_certificate" {
  command = plan

  variables {
    aliases         = ["app.example.com"]
    certificate_arn = "arn:aws:acm:us-east-1:111122223333:certificate/0f0e0d0c-0b0a-0908-0706-050403020100"
  }

  assert {
    condition     = aws_cloudfront_distribution.this.viewer_certificate[0].minimum_protocol_version == "TLSv1.2_2021"
    error_message = "With a certificate, viewers must use TLS 1.2 or later by default."
  }
}

run "an_application_can_require_tls_1_3" {
  command = plan

  variables {
    aliases            = ["app.example.com"]
    certificate_arn    = "arn:aws:acm:us-east-1:111122223333:certificate/0f0e0d0c-0b0a-0908-0706-050403020100"
    minimum_tls_policy = "TLSv1.3_2025"
  }

  assert {
    condition     = aws_cloudfront_distribution.this.viewer_certificate[0].minimum_protocol_version == "TLSv1.3_2025"
    error_message = "The chosen policy must be the distribution's."
  }
}

run "an_older_policy_is_refused" {
  command = plan

  variables {
    minimum_tls_policy = "TLSv1.1_2016"
  }

  expect_failures = [var.minimum_tls_policy]
}
