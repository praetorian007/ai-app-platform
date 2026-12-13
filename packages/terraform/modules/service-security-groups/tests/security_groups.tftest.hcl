# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {
  mock_data "aws_ec2_managed_prefix_list" {
    defaults = { id = "pl-0123456789abcdef0" }
  }
}

variables {
  name           = "app-dev"
  vpc_id         = "vpc-0123456789abcdef0"
  container_port = 8000
}

run "each_group_reached_only_from_the_one_before" {
  command = plan

  assert {
    condition     = aws_vpc_security_group_ingress_rule.load_balancer_from_cloudfront.prefix_list_id == "pl-0123456789abcdef0" && aws_vpc_security_group_ingress_rule.load_balancer_from_cloudfront.from_port == 443
    error_message = "The load balancer must accept only HTTPS from CloudFront's prefix list."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.load_balancer_from_cloudfront.cidr_ipv4 == null
    error_message = "The load balancer must not accept any address range."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.tasks_from_load_balancer.from_port == 8000 && aws_vpc_security_group_ingress_rule.tasks_from_load_balancer.cidr_ipv4 == null
    error_message = "The tasks must accept only the container port, from the load balancer's group."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.database_from_tasks.from_port == 5432 && aws_vpc_security_group_ingress_rule.database_from_tasks.cidr_ipv4 == null
    error_message = "The database must accept only its port, from the tasks' group."
  }
}

run "no_worker_group_unless_asked" {
  command = plan

  assert {
    condition     = length(aws_security_group.worker) == 0 && length(aws_vpc_security_group_ingress_rule.database_from_worker) == 0
    error_message = "Without a worker there must be no worker group, and nothing more admitted by the database."
  }
}

# Applied against the mocked provider, so the groups have IDs to compare; nothing is created in AWS.
run "nothing_reaches_the_worker" {
  command = apply

  variables {
    worker = true
  }

  assert {
    condition     = length(aws_security_group.worker) == 1
    error_message = "The worker must have its own group, not the tasks' group that admits the load balancer."
  }

  assert {
    condition = length([
      for rule in [aws_vpc_security_group_ingress_rule.load_balancer_from_cloudfront, aws_vpc_security_group_ingress_rule.tasks_from_load_balancer, aws_vpc_security_group_ingress_rule.database_from_tasks] :
      rule if rule.security_group_id == aws_security_group.worker[0].id
    ]) == 0 && aws_vpc_security_group_ingress_rule.database_from_worker[0].security_group_id == aws_security_group.database.id
    error_message = "No ingress rule may be on the worker's group."
  }

  assert {
    condition     = aws_vpc_security_group_egress_rule.worker_to_database[0].from_port == 5432 && aws_vpc_security_group_egress_rule.worker_to_database[0].cidr_ipv4 == null
    error_message = "The worker must reach the database only on its port, by group."
  }

  assert {
    condition     = aws_vpc_security_group_egress_rule.worker_https_out[0].from_port == 443 && aws_vpc_security_group_egress_rule.worker_https_out[0].to_port == 443
    error_message = "The worker's only other way out must be HTTPS."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.database_from_worker[0].from_port == 5432 && aws_vpc_security_group_ingress_rule.database_from_worker[0].cidr_ipv4 == null
    error_message = "The database must admit the worker only on its port, by group."
  }
}
