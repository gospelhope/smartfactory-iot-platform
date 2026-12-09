resource "aws_glue_catalog_database" "lake" { name = replace(local.name, "-", "_") }
resource "aws_s3_object" "etl" {
  bucket      = aws_s3_bucket.lake.id
  key         = "scripts/etl.py"
  source      = "${path.module}/glue/etl.py"
  source_hash = filemd5("${path.module}/glue/etl.py")
  depends_on  = [aws_s3_bucket_server_side_encryption_configuration.lake]
}
resource "aws_glue_job" "etl" {
  name              = "${local.name}-etl"
  role_arn          = aws_iam_role.service["glue"].arn
  glue_version      = "4.0"
  worker_type       = "G.1X"
  number_of_workers = var.glue_workers
  timeout           = 45
  max_retries       = 0
  command {
    name            = "glueetl"
    script_location = "s3://${aws_s3_bucket.lake.id}/${aws_s3_object.etl.key}"
    python_version  = "3"
  }
  default_arguments = {
    "--bucket"         = aws_s3_bucket.lake.id
    "--TempDir"        = "s3://${aws_s3_bucket.lake.id}/tmp/"
    "--job-language"   = "python"
    "--enable-metrics" = "true"
  }
  depends_on = [aws_iam_role_policy.service]
}
