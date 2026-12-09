locals {
  principals = {
    stream    = "lambda.amazonaws.com"
    api       = "lambda.amazonaws.com"
    scheduler = "lambda.amazonaws.com"
    risk      = "lambda.amazonaws.com"
    firehose  = "firehose.amazonaws.com"
    glue      = "glue.amazonaws.com"
    ml        = "sagemaker.amazonaws.com"
  }
  lake        = aws_s3_bucket.lake.arn
  key         = aws_kms_key.data.arn
  logs        = "arn:${local.partition}:logs:${var.region}:${local.account}:log-group:"
  kms_access  = { Effect = "Allow", Action = ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey", "kms:DescribeKey"], Resource = local.key }
  stream_read = { Effect = "Allow", Action = ["kinesis:DescribeStream", "kinesis:DescribeStreamSummary", "kinesis:GetRecords", "kinesis:GetShardIterator", "kinesis:ListShards"], Resource = aws_kinesis_stream.telemetry.arn }
  lambda_logs = { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${local.logs}/aws/lambda/${local.name}-*:*" }
  list_bucket = { Effect = "Allow", Action = ["s3:ListBucket", "s3:GetBucketLocation"], Resource = local.lake }
  policies = {
    stream = [local.lambda_logs, local.stream_read, local.kms_access,
      { Effect = "Allow", Action = ["kinesis:ListStreams"], Resource = "*" },
      { Effect = "Allow", Action = ["dynamodb:UpdateItem"], Resource = aws_dynamodb_table.state.arn },
    { Effect = "Allow", Action = ["sns:Publish"], Resource = aws_sns_topic.alerts.arn }]
    api = [local.lambda_logs, local.kms_access, { Effect = "Allow", Action = ["dynamodb:GetItem"], Resource = aws_dynamodb_table.state.arn }]
    scheduler = [local.lambda_logs, local.kms_access, local.list_bucket,
      { Effect = "Allow", Action = ["glue:StartJobRun", "glue:GetJobRun", "glue:GetJobRuns"], Resource = "arn:${local.partition}:glue:${var.region}:${local.account}:job/${local.name}-etl" },
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = "${local.lake}/ml/features/*" },
      { Effect = "Allow", Action = ["sagemaker:CreateTransformJob", "sagemaker:DescribeTransformJob"], Resource = "arn:${local.partition}:sagemaker:${var.region}:${local.account}:transform-job/${local.name}-*" },
      { Effect = "Allow", Action = ["sagemaker:DescribeModel"], Resource = "arn:${local.partition}:sagemaker:${var.region}:${local.account}:model/${local.name}-model" },
      { Effect = "Allow", Action = ["dynamodb:ExportTableToPointInTime"], Resource = aws_dynamodb_table.state.arn },
    { Effect = "Allow", Action = ["s3:PutObject", "s3:AbortMultipartUpload", "s3:PutObjectAcl"], Resource = "${local.lake}/dr/exports/*" }]
    risk     = [local.lambda_logs, local.kms_access, { Effect = "Allow", Action = ["s3:GetObject"], Resource = "${local.lake}/ml/predictions/*" }, { Effect = "Allow", Action = ["dynamodb:UpdateItem"], Resource = aws_dynamodb_table.state.arn }]
    firehose = [local.stream_read, local.kms_access, local.list_bucket, { Effect = "Allow", Action = ["s3:AbortMultipartUpload", "s3:GetObject", "s3:PutObject", "s3:ListMultipartUploadParts"], Resource = ["${local.lake}/bronze/*", "${local.lake}/errors/firehose/*"] }, { Effect = "Allow", Action = ["logs:PutLogEvents"], Resource = aws_cloudwatch_log_stream.firehose.arn }]
    glue = [local.kms_access, local.list_bucket,
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = ["${local.lake}/bronze/*", "${local.lake}/scripts/*", "${local.lake}/gold/*"] },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"], Resource = ["${local.lake}/silver/*", "${local.lake}/gold/*", "${local.lake}/ml/features/*", "${local.lake}/tmp/*"] },
      { Effect = "Allow", Action = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${local.logs}/aws-glue/*" },
    { Effect = "Allow", Action = ["cloudwatch:PutMetricData"], Resource = "*", Condition = { StringEquals = { "cloudwatch:namespace" = "Glue" } } }]
    ml = [local.kms_access, local.list_bucket,
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = ["${local.lake}/ml/features/*", "${local.lake}/ml/models/*"] },
      { Effect = "Allow", Action = ["s3:PutObject", "s3:AbortMultipartUpload"], Resource = "${local.lake}/ml/predictions/*" },
      { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      { Effect = "Allow", Action = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"], Resource = "arn:${local.partition}:ecr:${var.region}:${local.account}:repository/*" },
      { Effect = "Allow", Action = ["ec2:CreateNetworkInterface", "ec2:DeleteNetworkInterface", "ec2:DescribeNetworkInterfaces", "ec2:DescribeVpcs", "ec2:DescribeDhcpOptions", "ec2:DescribeSubnets", "ec2:DescribeSecurityGroups", "ec2:CreateNetworkInterfacePermission", "ec2:DeleteNetworkInterfacePermission"], Resource = "*" },
      { Effect = "Allow", Action = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${local.logs}/aws/sagemaker/*" },
    { Effect = "Allow", Action = ["cloudwatch:PutMetricData"], Resource = "*", Condition = { StringEquals = { "cloudwatch:namespace" = "AWS/SageMaker" } } }]
  }
}
resource "aws_iam_role" "service" {
  for_each           = local.principals
  name               = "${local.name}-${each.key}"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Principal = { Service = each.value }, Action = "sts:AssumeRole" }] })
}
resource "aws_iam_role_policy" "service" {
  for_each = local.policies
  role     = aws_iam_role.service[each.key].id
  policy   = jsonencode({ Version = "2012-10-17", Statement = each.value })
}
