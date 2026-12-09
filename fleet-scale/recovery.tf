# Optional in the lab; enable for the production design.
resource "aws_kms_key" "recovery" {
  provider                = aws.recovery
  count                   = var.enable_recovery ? 1 : 0
  description             = "SmartFactory recovery encryption"
  enable_key_rotation     = true
  deletion_window_in_days = 7
}
resource "aws_s3_bucket" "recovery" {
  provider      = aws.recovery
  count         = var.enable_recovery ? 1 : 0
  bucket        = "${local.name}-${local.account}-${var.recovery_region}-dr"
  force_destroy = false
}
resource "aws_s3_bucket_public_access_block" "recovery" {
  provider                = aws.recovery
  count                   = var.enable_recovery ? 1 : 0
  bucket                  = aws_s3_bucket.recovery[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_versioning" "recovery" {
  provider = aws.recovery
  count    = var.enable_recovery ? 1 : 0
  bucket   = aws_s3_bucket.recovery[0].id
  versioning_configuration { status = "Enabled" }
}
resource "aws_s3_bucket_server_side_encryption_configuration" "recovery" {
  provider = aws.recovery
  count    = var.enable_recovery ? 1 : 0
  bucket   = aws_s3_bucket.recovery[0].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.recovery[0].arn
    }
  }
}
resource "aws_s3_bucket_policy" "recovery_tls" {
  provider = aws.recovery
  count    = var.enable_recovery ? 1 : 0
  bucket   = aws_s3_bucket.recovery[0].id
  policy   = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Deny", Principal = "*", Action = "s3:*", Resource = [aws_s3_bucket.recovery[0].arn, "${aws_s3_bucket.recovery[0].arn}/*"], Condition = { Bool = { "aws:SecureTransport" = "false" } } }] })
}
resource "aws_iam_role" "replication" {
  count              = var.enable_recovery ? 1 : 0
  name               = "${local.name}-replication"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Principal = { Service = "s3.amazonaws.com" }, Action = "sts:AssumeRole" }] })
}
resource "aws_iam_role_policy" "replication" {
  count = var.enable_recovery ? 1 : 0
  role  = aws_iam_role.replication[0].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["s3:GetReplicationConfiguration", "s3:ListBucket"], Resource = aws_s3_bucket.lake.arn },
    { Effect = "Allow", Action = ["s3:GetObjectVersionForReplication", "s3:GetObjectVersionAcl", "s3:GetObjectVersionTagging"], Resource = "${aws_s3_bucket.lake.arn}/*" },
    { Effect = "Allow", Action = ["s3:ReplicateObject", "s3:ReplicateTags"], Resource = "${aws_s3_bucket.recovery[0].arn}/*" },
    { Effect = "Allow", Action = ["kms:Decrypt"], Resource = aws_kms_key.data.arn },
    { Effect = "Allow", Action = ["kms:Encrypt", "kms:GenerateDataKey"], Resource = aws_kms_key.recovery[0].arn }
  ] })
}
resource "aws_s3_bucket_replication_configuration" "lake" {
  count      = var.enable_recovery ? 1 : 0
  bucket     = aws_s3_bucket.lake.id
  role       = aws_iam_role.replication[0].arn
  depends_on = [aws_s3_bucket_versioning.lake, aws_s3_bucket_versioning.recovery, aws_iam_role_policy.replication]
  rule {
    id       = "lake-dr"
    status   = "Enabled"
    priority = 1
    filter {}
    delete_marker_replication { status = "Disabled" }
    source_selection_criteria {
      sse_kms_encrypted_objects { status = "Enabled" }
    }
    destination {
      bucket = aws_s3_bucket.recovery[0].arn
      encryption_configuration { replica_kms_key_id = aws_kms_key.recovery[0].arn }
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "recovery" {
  provider   = aws.recovery
  count      = var.enable_recovery ? 1 : 0
  bucket     = aws_s3_bucket.recovery[0].id
  depends_on = [aws_s3_bucket_versioning.recovery]
  rule {
    id     = "replica-retention"
    status = "Enabled"
    filter {}
    expiration { days = 365 }
    noncurrent_version_expiration { noncurrent_days = 30 }
  }
  rule {
    id     = "archive-bronze"
    status = "Enabled"
    filter { prefix = "bronze/" }
    transition {
      days          = 30
      storage_class = "GLACIER"
    }
  }
}
