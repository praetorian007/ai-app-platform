# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {}

variables {
  identifier            = "app-dev"
  database_name         = "app"
  instance_class        = "db.t4g.micro"
  allocated_storage     = 20
  subnet_ids            = ["subnet-0123456789abcdef0", "subnet-0123456789abcdef1"]
  security_group_ids    = ["sg-0123456789abcdef0"]
  backup_retention_days = 7
  deletion_protection   = true
}

run "private_encrypted_and_tls_only" {
  command = plan

  assert {
    condition     = !aws_db_instance.this.publicly_accessible
    error_message = "The database must not be publicly accessible."
  }

  assert {
    condition     = aws_db_instance.this.storage_encrypted
    error_message = "The database must be encrypted at rest."
  }

  assert {
    condition     = aws_db_instance.this.manage_master_user_password && aws_db_instance.this.password == null
    error_message = "RDS must manage the master password; Terraform must never hold one."
  }

  assert {
    condition     = anytrue([for parameter in aws_db_parameter_group.this.parameter : parameter.name == "rds.force_ssl" && parameter.value == "1"])
    error_message = "Connections without TLS must be refused."
  }

  assert {
    condition     = anytrue([for parameter in aws_db_parameter_group.this.parameter : parameter.name == "ssl_min_protocol_version" && parameter.value == "TLSv1.2"])
    error_message = "Connections must use TLS 1.2 or later."
  }

  assert {
    condition     = !aws_db_instance.this.skip_final_snapshot && aws_db_instance.this.deletion_protection
    error_message = "A protected database must keep a final snapshot."
  }
}

run "logs_hold_no_row_values_and_expire" {
  command = plan

  assert {
    condition     = anytrue([for parameter in aws_db_parameter_group.this.parameter : parameter.name == "log_error_verbosity" && parameter.value == "terse"])
    error_message = "An error's DETAIL, which quotes the failing row, must not be logged."
  }

  assert {
    condition = jsonencode({ for log, group in aws_cloudwatch_log_group.this : group.name => group.retention_in_days }) == jsonencode({
      "/aws/rds/instance/app-dev/postgresql" = 30
      "/aws/rds/instance/app-dev/upgrade"    = 30
    })
    error_message = "Each exported log's group must have a retention period."
  }

  assert {
    condition     = toset(keys(aws_cloudwatch_log_group.this)) == toset(aws_db_instance.this.enabled_cloudwatch_logs_exports)
    error_message = "Every log the instance exports must have a group created here."
  }
}

run "logs_are_kept_as_long_as_asked" {
  command = plan

  variables {
    log_retention_days = 90
  }

  assert {
    condition     = alltrue([for group in aws_cloudwatch_log_group.this : group.retention_in_days == 90])
    error_message = "The retention period given must be used."
  }
}

run "error_detail_cannot_be_turned_back_on" {
  command = plan

  variables {
    parameters = [{ name = "log_error_verbosity", value = "default" }]
  }

  expect_failures = [var.parameters]
}

run "further_parameters_with_their_apply_method" {
  command = plan

  variables {
    parameters = [
      { name = "shared_preload_libraries", value = "pgaudit", apply_method = "pending-reboot" },
      { name = "pgaudit.log", value = "ddl,role" },
    ]
  }

  assert {
    condition = anytrue([for parameter in aws_db_parameter_group.this.parameter :
      parameter.name == "shared_preload_libraries" && parameter.value == "pgaudit" && parameter.apply_method == "pending-reboot"
    ])
    error_message = "A static parameter must be set with the apply method given."
  }

  assert {
    condition = anytrue([for parameter in aws_db_parameter_group.this.parameter :
      parameter.name == "pgaudit.log" && parameter.value == "ddl,role" && parameter.apply_method == "immediate"
    ])
    error_message = "A parameter given without an apply method must apply immediately."
  }

  assert {
    condition     = length(aws_db_parameter_group.this.parameter) == 7
    error_message = "The application's parameters must be added to the module's five."
  }
}

run "the_modules_own_parameters_cannot_be_given" {
  command = plan

  variables {
    parameters = [{ name = "RDS.FORCE_SSL", value = "0" }]
  }

  expect_failures = [var.parameters]
}

run "an_unknown_apply_method_is_refused" {
  command = plan

  variables {
    parameters = [{ name = "work_mem", value = "8192", apply_method = "later" }]
  }

  expect_failures = [var.parameters]
}

run "a_parameter_given_twice_is_refused" {
  command = plan

  variables {
    parameters = [{ name = "work_mem", value = "8192" }, { name = "WORK_MEM", value = "4096" }]
  }

  expect_failures = [var.parameters]
}

run "the_logs_use_the_key_given" {
  command = plan

  variables {
    log_kms_key_arn = "arn:aws:kms:ap-southeast-2:111122223333:key/00000000-0000-4000-8000-000000000001"
  }

  assert {
    condition     = alltrue([for group in aws_cloudwatch_log_group.this : group.kms_key_id == var.log_kms_key_arn])
    error_message = "The key given must encrypt the logs."
  }
}
