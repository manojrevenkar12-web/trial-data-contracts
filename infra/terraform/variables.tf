variable "aws_region" {
  description = "Region of the landing bucket"
  type        = string
  default     = "eu-west-3"
}

variable "env" {
  description = "dev, test or prod"
  type        = string
  default     = "dev"
}

variable "snowflake_aws_iam_user_arn" {
  description = "STORAGE_AWS_IAM_USER_ARN from DESC INTEGRATION, after the first apply"
  type        = string
  default     = "arn:aws:iam::000000000000:user/placeholder"
}

variable "snowflake_external_id" {
  description = "STORAGE_AWS_EXTERNAL_ID from DESC INTEGRATION, after the first apply"
  type        = string
  default     = "placeholder"
}

variable "monthly_credit_quota" {
  description = "Warehouse credits a month before the transform warehouse is suspended"
  type        = number
  default     = 200
}
