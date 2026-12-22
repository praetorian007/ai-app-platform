# Planned with a mocked provider: no credentials and nothing created. The statements given to the
# policy document are checked, since a mocked provider does not render its JSON.
mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
}

variables {
  name                 = "app-boundary"
  allowed_services     = ["cloudformation", "ecs", "s3"]
  role_name_prefix     = "app-"
  protected_role_names = ["app-terraform", "app-deploy"]
}

run "a_role_is_changed_only_while_it_carries_the_boundary" {
  command = plan

  assert {
    condition = toset(flatten([
      for statement in data.aws_iam_policy_document.boundary.statement : statement.actions
      if statement.effect != "Deny" && length(statement.condition) == 0 && contains(statement.resources, "arn:aws:iam::111122223333:role/app-*")
    ])) == toset(["iam:PassRole", "iam:TagRole", "iam:UntagRole"])
    error_message = "Without the boundary's condition a role may only be passed and tagged, never changed, deleted or given a new trust policy."
  }

  assert {
    condition = alltrue([
      for condition in flatten([for statement in data.aws_iam_policy_document.boundary.statement : tolist(statement.condition)]) :
      condition.test == "StringEquals" && condition.variable == "iam:PermissionsBoundary" && toset(condition.values) == toset(["arn:aws:iam::111122223333:policy/app-boundary"])
    ])
    error_message = "The condition must name this boundary."
  }

  assert {
    condition = alltrue([
      for action in ["iam:CreateRole", "iam:PutRolePolicy", "iam:AttachRolePolicy", "iam:UpdateAssumeRolePolicy", "iam:DeleteRole"] :
      contains(flatten([for statement in data.aws_iam_policy_document.boundary.statement : statement.actions if length(statement.condition) > 0]), action)
    ])
    error_message = "A pipeline must still be able to manage the application's own roles."
  }
}

run "no_statement_allows_all_of_iam" {
  command = plan

  assert {
    condition = alltrue([
      for action in flatten([for statement in data.aws_iam_policy_document.boundary.statement : statement.actions if statement.effect != "Deny"]) :
      !contains(["*", "iam:*"], action)
    ])
    error_message = "IAM must be allowed only action by action."
  }
}

run "the_boundary_and_the_protected_roles_are_kept" {
  command = plan

  assert {
    condition = anytrue([
      for statement in data.aws_iam_policy_document.boundary.statement :
      statement.effect == "Deny" && toset(statement.resources) == toset(["arn:aws:iam::111122223333:role/app-terraform", "arn:aws:iam::111122223333:role/app-deploy"]) &&
      length(setsubtract([
        "iam:AttachRolePolicy", "iam:DeleteRole", "iam:DeleteRolePolicy", "iam:DetachRolePolicy", "iam:PutRolePermissionsBoundary",
        "iam:PutRolePolicy", "iam:UpdateAssumeRolePolicy", "iam:UpdateRole", "iam:UpdateRoleDescription",
      ], statement.actions)) == 0
    ])
    error_message = "No role under the boundary may change a protected role, including who can assume it."
  }

  assert {
    condition = anytrue([
      for statement in data.aws_iam_policy_document.boundary.statement :
      statement.effect == "Deny" && contains(statement.resources, "arn:aws:iam::111122223333:policy/app-boundary") &&
      length(setsubtract(["iam:CreatePolicyVersion", "iam:DeleteRolePermissionsBoundary", "iam:SetDefaultPolicyVersion"], statement.actions)) == 0
    ])
    error_message = "Nothing under the boundary may change or remove it."
  }
}

run "the_pipelines_roles_must_be_named" {
  command = plan

  variables {
    protected_role_names = []
  }

  expect_failures = [var.protected_role_names]
}

run "a_protected_role_is_named_in_full" {
  command = plan

  variables {
    protected_role_names = ["app-*"]
  }

  expect_failures = [var.protected_role_names]
}
