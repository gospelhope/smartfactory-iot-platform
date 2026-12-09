locals {
  functions = toset(["stream", "api", "scheduler", "risk"])
}
data "archive_file" "function" {
  for_each    = local.functions
  type        = "zip"
  source_file = "${path.module}/lambda/${each.key}.py"
  output_path = "${path.module}/${each.key}.zip"
}
resource "aws_cloudwatch_log_group" "function" {
  for_each          = local.functions
  name              = "/aws/lambda/${local.name}-${each.key}"
  retention_in_days = 14
}
resource "aws_lambda_function" "function" {
  for_each         = local.functions
  function_name    = "${local.name}-${each.key}"
  role             = aws_iam_role.service[each.key].arn
  runtime          = "python3.12"
  handler          = "${each.key}.handler"
  filename         = data.archive_file.function[each.key].output_path
  source_code_hash = data.archive_file.function[each.key].output_base64sha256
  timeout          = each.key == "risk" ? 120 : 30
  memory_size      = each.key == "risk" ? 512 : 256
  environment {
    variables = {
      TABLE                 = aws_dynamodb_table.state.name
      TABLE_ARN             = aws_dynamodb_table.state.arn
      TOPIC                 = aws_sns_topic.alerts.arn
      BUCKET                = aws_s3_bucket.lake.id
      KMS_KEY               = aws_kms_key.data.arn
      GLUE_JOB              = "${local.name}-etl"
      MODEL                 = var.model_image_uri != "" && var.model_artifact_uri != "" ? "${local.name}-model" : ""
      NAME                  = local.name
      TEMPERATURE_THRESHOLD = tostring(var.temperature_threshold)
    }
  }
  depends_on = [aws_iam_role_policy.service, aws_cloudwatch_log_group.function]
}
resource "aws_lambda_event_source_mapping" "stream" {
  event_source_arn                   = aws_kinesis_stream.telemetry.arn
  function_name                      = aws_lambda_function.function["stream"].arn
  starting_position                  = "TRIM_HORIZON"
  enabled                            = var.enable_stream_consumer
  batch_size                         = 100
  maximum_batching_window_in_seconds = 1
  parallelization_factor             = 2
  function_response_types            = ["ReportBatchItemFailures"]
  bisect_batch_on_function_error     = true
}
resource "aws_lambda_permission" "s3_risk" {
  statement_id   = "S3RiskOutputs"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.function["risk"].function_name
  principal      = "s3.amazonaws.com"
  source_arn     = aws_s3_bucket.lake.arn
  source_account = local.account
}
resource "aws_s3_bucket_notification" "risk" {
  bucket = aws_s3_bucket.lake.id
  lambda_function {
    lambda_function_arn = aws_lambda_function.function["risk"].arn
    events              = ["s3:ObjectCreated:*"]
    filter_prefix       = "ml/predictions/"
    filter_suffix       = ".out"
  }
  depends_on = [aws_lambda_permission.s3_risk]
}
resource "aws_sns_topic" "alerts" { name = "${local.name}-alerts" }
resource "aws_sns_topic_subscription" "email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}
