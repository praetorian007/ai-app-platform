# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {
  mock_data "aws_serverlessapplicationrepository_application" {
    defaults = {
      semantic_version = "1.0.0"
      template_url     = "https://templates.example/rotation.yaml"
    }
  }
}

variables {
  name               = "app-dev"
  region             = "ap-southeast-2"
  subnet_ids         = ["subnet-0123456789abcdef0"]
  security_group_ids = ["sg-0123456789abcdef0"]
}

run "an_operator_installs_it_with_their_own_credentials" {
  command = plan

  assert {
    condition     = aws_cloudformation_stack.rotation.name == "app-dev-rotation" && aws_cloudformation_stack.rotation.parameters.functionName == "app-dev-rotation"
    error_message = "The stack and the function must be named for the application."
  }
}

run "a_pipeline_installs_it_through_the_role_given" {
  command = plan

  variables {
    cloudformation_role_arn = "arn:aws:iam::111122223333:role/app-cloudformation"
  }

  assert {
    condition     = aws_cloudformation_stack.rotation.iam_role_arn == "arn:aws:iam::111122223333:role/app-cloudformation"
    error_message = "CloudFormation must use the role given."
  }
}
