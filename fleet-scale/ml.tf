# A trained artifact and compatible inference image are required, not invented.
resource "aws_sagemaker_model" "maintenance" {
  count              = var.model_image_uri != "" && var.model_artifact_uri != "" ? 1 : 0
  name               = "${local.name}-model"
  execution_role_arn = aws_iam_role.service["ml"].arn
  primary_container {
    image          = var.model_image_uri
    model_data_url = var.model_artifact_uri
  }
  vpc_config {
    security_group_ids = [aws_security_group.ml.id]
    subnets            = aws_subnet.private[*].id
  }
  depends_on = [aws_iam_role_policy.service]
}
