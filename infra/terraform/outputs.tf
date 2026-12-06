output "landing_bucket" {
  value = aws_s3_bucket.landing.bucket
}

output "snowflake_reader_role_arn" {
  value = aws_iam_role.snowflake_reader.arn
}

output "agent_role" {
  value = snowflake_account_role.agent_reader.name
}
