variable "region" {
  type    = string
  default = "us-east-1"
}
variable "recovery_region" {
  type    = string
  default = "us-west-2"
}
variable "environment" {
  type    = string
  default = "lab"
  validation {
    condition     = contains(["lab", "prod"], var.environment)
    error_message = "Use lab or prod."
  }
}
variable "shard_count" {
  type    = number
  default = 1
  validation {
    condition     = var.shard_count >= 1 && floor(var.shard_count) == var.shard_count
    error_message = "Shard count must be a positive integer."
  }
}
variable "enable_recovery" {
  type    = bool
  default = false
}
variable "alert_email" {
  type    = string
  default = ""
}
variable "temperature_threshold" {
  type    = number
  default = 85
}
variable "glue_workers" {
  type    = number
  default = 2
}
variable "model_image_uri" {
  description = "Approved SageMaker-compatible inference image URI; blank skips model creation."
  type        = string
  default     = ""
}
variable "model_artifact_uri" {
  description = "S3 URI of a trained model tar.gz in this project's ml/models/ prefix."
  type        = string
  default     = ""
}
variable "enable_stream_consumer" {
  type    = bool
  default = true
}
