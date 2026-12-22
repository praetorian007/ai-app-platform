# RDS for PostgreSQL (the template's 12-aws-deployment.md#database): private, encrypted at rest, TLS
# required, and with a master password RDS creates, keeps in Secrets Manager and rotates itself,
# so no password passes through Terraform or its state.
resource "aws_db_subnet_group" "this" {
  name       = var.identifier
  subnet_ids = var.subnet_ids
}

resource "aws_db_parameter_group" "this" {
  name   = var.identifier
  family = "postgres${var.engine_version}"

  # Connections without TLS are refused, and TLS older than 1.2 too, whatever RDS's default.
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }

  parameter {
    name  = "ssl_min_protocol_version"
    value = "TLSv1.2"
  }

  parameter {
    name  = "log_connections"
    value = "1"
  }

  parameter {
    name  = "log_disconnections"
    value = "1"
  }

  # An error's DETAIL quotes the row that failed ("Failing row contains (...)"), which may hold personal
  # data, so it is left out of the log. The message and the statement are still logged.
  parameter {
    name  = "log_error_verbosity"
    value = "terse"
  }

  # The application's own parameters, such as shared_preload_libraries for pgAudit. A static parameter
  # takes effect only when the instance restarts, so it is given with the apply method pending-reboot.
  dynamic "parameter" {
    for_each = var.parameters
    content {
      name         = parameter.value.name
      value        = parameter.value.value
      apply_method = parameter.value.apply_method
    }
  }
}

# The log groups the instance writes to. Created here, before the instance, so that they have a
# retention period: RDS would otherwise create them itself, and CloudWatch would keep them for ever.
# A customer-managed key is optional (AWS-0017); without one, CloudWatch encrypts them with its own key.
# The names are those the instance exports, below.
#trivy:ignore:AWS-0017
resource "aws_cloudwatch_log_group" "this" {
  for_each = toset(["postgresql", "upgrade"])

  name              = "/aws/rds/instance/${var.identifier}/${each.value}"
  retention_in_days = var.log_retention_days
  kms_key_id        = var.log_kms_key_arn
}

# IAM database authentication is not used: the application's users sign in with passwords from
# Secrets Manager, which rotate (AWS-0176).
#trivy:ignore:AWS-0176
resource "aws_db_instance" "this" {
  identifier     = var.identifier
  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = var.instance_class
  db_name        = var.database_name

  allocated_storage     = var.allocated_storage
  max_allocated_storage = var.allocated_storage * 2
  storage_type          = "gp3"
  storage_encrypted     = true
  kms_key_id            = var.kms_key_arn

  username                      = var.master_username
  manage_master_user_password   = true
  master_user_secret_kms_key_id = var.kms_key_arn

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = var.security_group_ids
  parameter_group_name   = aws_db_parameter_group.this.name
  publicly_accessible    = false
  multi_az               = var.multi_az
  ca_cert_identifier     = "rds-ca-rsa2048-g1"

  backup_retention_period   = var.backup_retention_days
  copy_tags_to_snapshot     = true
  deletion_protection       = var.deletion_protection
  skip_final_snapshot       = !var.deletion_protection
  final_snapshot_identifier = var.deletion_protection ? "${var.identifier}-final" : null

  auto_minor_version_upgrade          = true
  performance_insights_enabled        = true
  performance_insights_kms_key_id     = var.kms_key_arn
  enabled_cloudwatch_logs_exports     = ["postgresql", "upgrade"]
  iam_database_authentication_enabled = false
  apply_immediately                   = false

  depends_on = [aws_cloudwatch_log_group.this]
}
