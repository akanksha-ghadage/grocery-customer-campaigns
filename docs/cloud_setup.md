# Run it on AWS and Snowflake

The finished tables can also be built in the cloud: the source files go to an S3 bucket, Snowflake loads them, and the
same dbt models run there. The last step checks that Snowflake gives the same row counts and totals as PostgreSQL.

**Status:** tested on this computer with local stand-ins for S3 (moto) and Snowflake (fakesnow). Not yet run on real accounts.

## Cost

- New AWS accounts get [free credits](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier.html). The files are small.
- Snowflake's [trial](https://docs.snowflake.com/en/user-guide/admin-trial-account) lasts 30 days and needs no card.
- `cloud/snowflake_setup.sql` uses the smallest warehouse, switches it off after a minute, and stops it at 5 credits a month.

## 1. AWS

1. Create a private S3 bucket. Leave "Block all public access" on.
2. Create an IAM role named `grocery-snowflake-read` that may only read `raw/` in that bucket:

   ```json
   {"Version": "2012-10-17", "Statement": [
     {"Effect": "Allow", "Action": ["s3:GetObject", "s3:GetObjectVersion"], "Resource": "arn:aws:s3:::<bucket>/raw/*"},
     {"Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::<bucket>",
      "Condition": {"StringLike": {"s3:prefix": ["raw/*"]}}}]}
   ```

## 2. Snowflake

1. Make a key pair for the scripts. The private key stays on your computer.

   ```bash
   openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out snowflake_key.p8 -nocrypt
   openssl rsa -in snowflake_key.p8 -pubout -out snowflake_key.pub
   ```

2. Fill in the three `<...>` values in `cloud/snowflake_setup.sql` and run it in a worksheet.
3. Copy the two values it prints into the AWS role's trust policy, so only this Snowflake account can use the role.

## 3. Load, build and compare

```bash
pip install -r requirements.txt -r requirements-cloud.txt
export S3_BUCKET=<bucket> SNOWFLAKE_ACCOUNT=<account> SNOWFLAKE_PRIVATE_KEY_PATH=<path to snowflake_key.p8>
python -m pipeline.to_s3
python -m pipeline.load_snowflake
cd dbt && dbt build --profiles-dir . --target cloud && cd ..
python -m pipeline.compare_snowflake
```

## 4. Refresh it every week

`.github/workflows/cloud.yml` runs the same steps every Monday. It stays off until the repository variable `CLOUD_READY`
is `true`. It also needs the variables `S3_BUCKET`, `AWS_REGION` and `AWS_UPLOAD_ROLE`, and the secrets `SNOWFLAKE_ACCOUNT` and
`SNOWFLAKE_PRIVATE_KEY`. GitHub signs in to AWS with a short-lived token
([how to set it up](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)).
