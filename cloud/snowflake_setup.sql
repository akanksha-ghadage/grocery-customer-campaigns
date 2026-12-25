-- Run once in a Snowflake worksheet as ACCOUNTADMIN. Replace the three <...> values first.
-- docs/cloud_setup.md explains each step.

-- 1. A small warehouse that switches itself off after a minute, and a hard limit on spending.
create warehouse if not exists grocery_wh
    warehouse_size = xsmall auto_suspend = 60 auto_resume = true initially_suspended = true;
create resource monitor if not exists grocery_limit
    with credit_quota = 5 frequency = monthly start_timestamp = immediately
    triggers on 80 percent do notify on 100 percent do suspend_immediate;
alter warehouse grocery_wh set resource_monitor = grocery_limit;

-- 2. A database, and a role that can use nothing else.
create database if not exists grocery;
create schema if not exists grocery.raw;
create role if not exists grocery_role;
grant usage on warehouse grocery_wh to role grocery_role;
grant usage, create schema on database grocery to role grocery_role;
grant all on schema grocery.raw to role grocery_role;

-- 3. A user for the scripts. It signs in with a key, so no password is stored anywhere.
create user if not exists grocery_loader
    type = service default_role = grocery_role default_warehouse = grocery_wh
    rsa_public_key = '<public key, without the BEGIN and END lines>';
grant role grocery_role to user grocery_loader;

-- 4. Permission to read one folder of one S3 bucket, through an AWS role. No AWS keys are stored here.
create storage integration if not exists grocery_s3
    type = external_stage storage_provider = 's3' enabled = true
    storage_aws_role_arn = 'arn:aws:iam::<AWS account number>:role/grocery-snowflake-read'
    storage_allowed_locations = ('s3://<bucket>/raw/');
grant usage on integration grocery_s3 to role grocery_role;

create file format if not exists grocery.raw.parquet_file type = parquet use_logical_type = true;
create stage if not exists grocery.raw.landing
    url = 's3://<bucket>/raw/' storage_integration = grocery_s3 file_format = grocery.raw.parquet_file;
grant usage on file format grocery.raw.parquet_file to role grocery_role;
grant usage on stage grocery.raw.landing to role grocery_role;

-- 5. Copy STORAGE_AWS_IAM_USER_ARN and STORAGE_AWS_EXTERNAL_ID from this result into the AWS role's trust policy.
desc integration grocery_s3;
