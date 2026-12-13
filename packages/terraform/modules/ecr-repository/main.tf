# An image repository: tags are immutable, so a tag always names the same build; every image is
# scanned when pushed; old images expire (the template's 12-aws-deployment.md#compute).
# A customer-managed key is optional (AWS-0033); without one, ECR encrypts with an AWS-managed key.
#trivy:ignore:AWS-0033
resource "aws_ecr_repository" "this" {
  name                 = var.name
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = var.kms_key_arn == null ? "AES256" : "KMS"
    kms_key         = var.kms_key_arn
  }
}

resource "aws_ecr_lifecycle_policy" "this" {
  repository = aws_ecr_repository.this.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the most recent ${var.keep_images} images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = var.keep_images
      }
      action = { type = "expire" }
    }]
  })
}

# Other accounts' roles may read images, to copy a release into their own repository, and nothing
# else. Without any, the repository has no policy and only its own account reaches it.
resource "aws_ecr_repository_policy" "pull" {
  count      = length(var.pull_role_arns) > 0 ? 1 : 0
  repository = aws_ecr_repository.this.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "PullFromNamedRoles"
      Effect    = "Allow"
      Principal = { AWS = var.pull_role_arns }
      Action    = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    }]
  })
}
