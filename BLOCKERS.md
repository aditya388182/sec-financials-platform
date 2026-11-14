# BLOCKERS.md: things that need your accounts, money or secrets

Everything below was skipped because it needs your AWS account, DNS, GitHub settings, Snowflake account or secrets.
Everything else was built and run on the build box. Do the steps in order. Replace `<...>` placeholders.
Nothing here was run by Claude Code: no `terraform apply`, no push, no AWS or Snowflake calls.

---

## B-1 Phase 7a: Snowflake (SNOWFLAKE_ACCOUNT is not set in .env)

Code is ready but has never run against Snowflake: `load.load_snowflake`, the dbt `snowflake` target and the two
`adapter.dispatch` macros' Snowflake branches, `scripts/adapter_diff.py`, `scripts/snowflake_cost.py`. Expect to fix small
things on the first run (record them in DECISIONS.md).

1. Sign up for the Snowflake trial at https://signup.snowflake.com (Standard edition, AWS, the same region as your AWS stack,
   e.g. US East (N. Virginia)). Note the account identifier shown in the welcome email or under your name (bottom left) >
   Account > "Copy account identifier": it looks like `ORGNAME-ACCOUNTNAME`.
2. On the build box, create the key pair (the private key never leaves the box and is never committed):
   ```bash
   mkdir -p ~/.snowflake && chmod 700 ~/.snowflake
   openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out ~/.snowflake/rsa_key.p8 -nocrypt
   openssl rsa -in ~/.snowflake/rsa_key.p8 -pubout -out ~/.snowflake/rsa_key.pub
   chmod 600 ~/.snowflake/rsa_key.p8
   grep -v -- '-----' ~/.snowflake/rsa_key.pub | tr -d '\n'; echo   # the one-line public key for step 3
   ```
3. Snowsight > Projects > Worksheets > + SQL Worksheet. Paste `snowflake/setup.sql`, replace `<PUBLIC_KEY>` with the line
   printed in step 2, role ACCOUNTADMIN, Run All. It creates SECFIN_WH (XS, auto-suspend 60 s), the SECFIN_MONITOR resource
   monitor (20 credits/month, suspends at 100%), database SECFIN, role SECFIN_ROLE and service user SECFIN_SVC.
4. In `.env` on the build box set (the other SNOWFLAKE_* defaults in `.env.example` already match setup.sql):
   ```
   SNOWFLAKE_ACCOUNT=<ORGNAME-ACCOUNTNAME>
   ```
5. Run, from the repo root:
   ```bash
   make load && make dbt           # DuckDB from the same Parquet (results/dbt.json)
   make snowflake-load             # PUT + COPY INTO SECFIN.RAW
   make snowflake-dbt              # same dbt project, target snowflake (results/dbt_snowflake.json)
   make adapter-diff               # results/adapter_diff.json: must match exactly; explain any difference
   make snowflake-cost             # results/snowflake_cost.json (ACCOUNT_USAGE lags up to 3 hours: rerun later)
   ```
   Optional: run the DAG on Snowflake with `make run-daily CONF='{"warehouse": "snowflake"}'` (Airflow up, .env loaded).
6. When done with the trial: Snowsight > Admin > Warehouses > SECFIN_WH > Suspend (auto-suspend already does this after 60 s).

## B-2 Phase 7b: AWS, DNS, GitHub and deploy (always yours)

Costs about $50-70 a month while the app stack is up (SPEC 14); `make infra-down` pauses it.

### 1. AWS account safety
1. Sign in to the AWS console as an admin of your own account. Billing > Budgets is created by Terraform in step 2, but turn
   on MFA for the root user first (IAM > Security recommendations).
2. Install and log in to the AWS CLI on your laptop: `aws configure sso` (or `aws configure` with your own user). Check:
   `aws sts get-caller-identity`.

### 2. Bootstrap stack (from your laptop, once)
```bash
cd infra/bootstrap
cat > terraform.tfvars <<'EOF'
aws_region         = "us-east-1"
github_owner       = "<your GitHub user, e.g. aditya388182>"
budget_email       = "<your email for budget alerts>"
monthly_budget_usd = 75
EOF
terraform init && terraform apply          # review the plan: S3 x3, ECR x3, OIDC provider, deploy role, budget
terraform output                            # note state_bucket, data_bucket, deploy_role_arn, ecr_repositories
cp backend.tf.after-apply backend.tf        # set bucket = <state_bucket> in backend.tf
terraform init -migrate-state               # answer yes: state moves into the bucket
```
Confirm the AWS Budgets subscription email.

### 3. GitHub repository and environment
1. Create the public repo `sec-financials-platform` on GitHub (no README), then on the build box:
   `git remote add origin git@github.com:<owner>/sec-financials-platform.git` (do not push yet).
2. Repo > Settings > Environments > New environment `production` (optionally add yourself as a required reviewer).
3. Repo > Settings > Secrets and variables > Actions > Variables tab > New repository variable, four times:
   - `AWS_REGION` = `us-east-1`
   - `AWS_DEPLOY_ROLE_ARN` = `<deploy_role_arn output>`
   - `APP_HOST` = `sec.<your domain>`
   - `DATA_BUCKET` = `<data_bucket output>`
4. Secrets tab > New repository secret `SEC_USER_AGENT` = `Your Name your-email` (used only by the nightly live contract
   test). No AWS keys are stored anywhere: deploy uses OIDC.

### 4. First push (builds and pushes the images)
```bash
git push -u origin main
```
CI runs (pipeline, api, web, e2e, infra, images). When it is green, the deploy workflow pushes the three images tagged with
the commit SHA, then notes "The app stack is not applied" (expected on the first run). Note the SHA: `git rev-parse HEAD`.
If a CI job fails here, it is the first time these workflows run on GitHub's runners (they were only YAML-checked locally,
not actionlint-checked): fix and push again.

### 5. App stack
```bash
cd infra/app
cp backend.hcl.example backend.hcl          # bucket = <state_bucket output>
cat > terraform.tfvars <<'EOF'
aws_region  = "us-east-1"
app_host    = "sec.<your domain>"
data_bucket = "<data_bucket output>"
EOF
terraform init -backend-config=backend.hcl
# The certificate must be validated before the HTTPS listener can be created: create it first, then add the DNS record.
terraform apply -var image_tag=<SHA> -target=module.alb.aws_acm_certificate.this
terraform output acm_validation_records     # add this CNAME at your DNS provider (step 6), wait until it resolves
```

### 6. DNS (at your DNS provider)
1. Add the ACM validation CNAME from `acm_validation_records` (name and value exactly as shown; TTL 300).
2. Check: `dig +short CNAME <name>` returns the value.

### 7. Secrets, then the rest of the app stack
1. Apply everything: `terraform apply -var image_tag=<SHA>` (from infra/app; this waits for ACM validation, then creates
   RDS, which takes about 10 minutes).
2. Set the secret values (they are created empty; never put them in Terraform):
   ```bash
   aws secretsmanager put-secret-value --secret-id secfin/sec-user-agent --secret-string 'Your Name your-email'
   aws secretsmanager put-secret-value --secret-id secfin/cursor-secret --secret-string "$(openssl rand -hex 32)"
   # only if you did B-1:
   aws secretsmanager put-secret-value --secret-id secfin/snowflake-private-key --secret-string "$(cat ~/.snowflake/rsa_key.p8)"
   ```
3. Restart the web service so tasks pick up the secrets:
   `aws ecs update-service --cluster secfin --service secfin-web --force-new-deployment`
4. Point the app host at the ALB: add a CNAME `sec.<your domain>` -> `<alb_dns_name output>` (or an alias record if your DNS
   is Route 53).

### 8. Deploy and run the pipeline on Fargate
1. GitHub > Actions > deploy > Run workflow (branch main, leave "run pipeline once" unchecked): registers task definitions,
   updates the service, waits for stability, runs `scripts/smoke_test.py https://sec.<domain>` and uploads
   `deploy_smoke.json` as an artifact. Download it into `results/`.
2. GitHub > Actions > deploy > Run workflow with "run pipeline once" checked: one Fargate RunTask of the pipeline (first run =
   full extract, about 5-10 minutes; the DuckDB file is rebuilt from S3 each run). The first run should use backfill mode:
   instead, run it once from the console or CLI with the container override
   `DAG_CONF={"backfill": true}`:
   ```bash
   aws ecs run-task --cluster secfin --launch-type FARGATE --task-definition secfin-pipeline \
     --network-configuration "awsvpcConfiguration={subnets=[<subnet ids from terraform output pipeline_network>],securityGroups=[<sg>],assignPublicIp=ENABLED}" \
     --overrides '{"containerOverrides":[{"name":"pipeline","environment":[{"name":"DAG_CONF","value":"{\"backfill\": true}"}]}]}'
   ```
   After that the EventBridge schedule runs it daily at 06:00 UTC.

### 9. Phase 7b check
```bash
curl -I https://sec.<your domain>             # 200 with a valid certificate
```
The Pipeline Status page shows the Fargate run (also a row in pipeline.runs). Then on the build box: `make results readme
bullets` and commit `results/deploy_smoke.json`.

### Pausing
`make infra-down IMAGE_TAG=<SHA>` destroys only the app stack (RDS data is rebuilt by the next pipeline run from S3). The
bootstrap stack and the data bucket stay (cents per month).
