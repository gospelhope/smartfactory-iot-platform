resource "aws_kinesis_stream" "telemetry" {
  name             = "${local.name}-telemetry"
  shard_count      = var.shard_count
  retention_period = 24
  encryption_type  = "KMS"
  kms_key_id       = aws_kms_key.data.arn
  stream_mode_details { stream_mode = "PROVISIONED" }
}
resource "aws_kinesis_firehose_delivery_stream" "bronze" {
  name        = "${local.name}-bronze"
  destination = "extended_s3"
  kinesis_source_configuration {
    kinesis_stream_arn = aws_kinesis_stream.telemetry.arn
    role_arn           = aws_iam_role.service["firehose"].arn
  }
  extended_s3_configuration {
    role_arn            = aws_iam_role.service["firehose"].arn
    bucket_arn          = aws_s3_bucket.lake.arn
    kms_key_arn         = aws_kms_key.data.arn
    prefix              = "bronze/!{timestamp:yyyy/MM/dd/HH}/"
    error_output_prefix = "errors/firehose/!{firehose:error-output-type}/!{timestamp:yyyy/MM/dd}/"
    buffering_size      = 64
    buffering_interval  = 60
    compression_format  = "GZIP"
    processing_configuration {
      enabled = true
      processors { type = "AppendDelimiterToRecord" }
    }
    cloudwatch_logging_options {
      enabled         = true
      log_group_name  = aws_cloudwatch_log_group.firehose.name
      log_stream_name = aws_cloudwatch_log_stream.firehose.name
    }
  }
  depends_on = [aws_iam_role_policy.service]
}
