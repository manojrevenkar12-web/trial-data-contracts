# Snowflake: one database, a schema per layer, small auto-suspending warehouses, a credit cap, least-privilege roles
# (the agent reads marts only) and a masking policy as a second line behind pseudonymisation at load.
resource "snowflake_database" "trial" {
  name    = "TRIAL_DATA"
  comment = "Clinical trial operations data (${var.env})"
}

resource "snowflake_schema" "layer" {
  for_each = toset(["RAW", "STAGING", "MARTS"])
  database = snowflake_database.trial.name
  name     = each.key
}

resource "snowflake_warehouse" "transform" {
  name                = "TRANSFORM_XS"
  warehouse_size      = "XSMALL"
  auto_suspend        = 60
  auto_resume         = "true"
  initially_suspended = true
}

resource "snowflake_warehouse" "agent" {
  name                = "AGENT_XS"
  warehouse_size      = "XSMALL"
  auto_suspend        = 60
  auto_resume         = "true"
  initially_suspended = true
}

resource "snowflake_resource_monitor" "transform" {
  name                      = "TRANSFORM_MONTHLY"
  credit_quota              = var.monthly_credit_quota
  frequency                 = "MONTHLY"
  start_timestamp           = "IMMEDIATELY"
  notify_triggers           = [75, 90]
  suspend_trigger           = 100
  suspend_immediate_trigger = 110
}

resource "snowflake_storage_integration" "landing" {
  name                      = "TRIAL_LANDING_S3"
  type                      = "EXTERNAL_STAGE"
  storage_provider          = "S3"
  enabled                   = true
  storage_aws_role_arn      = aws_iam_role.snowflake_reader.arn
  storage_allowed_locations = ["s3://${aws_s3_bucket.landing.bucket}/incoming/"]
}

resource "snowflake_account_role" "loader" {
  name = "LOADER"
}

resource "snowflake_account_role" "transformer" {
  name = "TRANSFORMER"
}

resource "snowflake_account_role" "agent_reader" {
  name    = "AGENT_READER"
  comment = "What the early-warning agent and the question service may read: marts, nothing raw"
}

resource "snowflake_grant_privileges_to_account_role" "loader_raw" {
  account_role_name = snowflake_account_role.loader.name
  privileges        = ["USAGE", "CREATE TABLE", "CREATE STAGE"]
  on_schema {
    schema_name = "\"${snowflake_database.trial.name}\".\"RAW\""
  }
}

resource "snowflake_grant_privileges_to_account_role" "transformer_schemas" {
  for_each          = snowflake_schema.layer
  account_role_name = snowflake_account_role.transformer.name
  privileges        = ["USAGE", "CREATE TABLE", "CREATE VIEW"]
  on_schema {
    schema_name = "\"${snowflake_database.trial.name}\".\"${each.key}\""
  }
}

resource "snowflake_grant_privileges_to_account_role" "agent_marts" {
  account_role_name = snowflake_account_role.agent_reader.name
  privileges        = ["USAGE"]
  on_schema {
    schema_name = "\"${snowflake_database.trial.name}\".\"MARTS\""
  }
}

resource "snowflake_grant_privileges_to_account_role" "agent_future_tables" {
  account_role_name = snowflake_account_role.agent_reader.name
  privileges        = ["SELECT"]
  on_schema_object {
    future {
      object_type_plural = "TABLES"
      in_schema          = "\"${snowflake_database.trial.name}\".\"MARTS\""
    }
  }
}

resource "snowflake_grant_privileges_to_account_role" "agent_warehouse" {
  account_role_name = snowflake_account_role.agent_reader.name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "WAREHOUSE"
    object_name = snowflake_warehouse.agent.name
  }
}

resource "snowflake_masking_policy" "birth_year_only" {
  name     = "BIRTH_YEAR_ONLY"
  database = snowflake_database.trial.name
  schema   = "RAW"
  argument {
    name = "VAL"
    type = "VARCHAR"
  }
  body             = "case when is_role_in_session('PRIVACY_ADMIN') then VAL else left(VAL, 4) end"
  return_data_type = "VARCHAR"
  depends_on       = [snowflake_schema.layer]
}
