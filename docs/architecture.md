# Architecture

## Data flow

```mermaid
flowchart LR
  subgraph sources[SEC EDGAR]
    T[company_tickers_exchange.json]
    FR[frames API]
    SUB[submissions]
    CF[companyfacts]
  end
  T & FR --> UNI["make universe<br/>top 500 by revenue (frames CY2025)"]
  UNI --> CSV[(pipeline/universe/universe.csv)]
  CSV --> DET[detect_new_filings]
  SUB --> DET
  DET -->|changed CIKs| EXT[extract_companyfacts]
  CF --> EXT
  EXT --> RAW[("S3 raw/date=D/CIK.json.gz")]
  RAW --> FLAT[flatten_to_parquet]
  FLAT --> PQ[("S3 parquet/{facts,companies,former_names,filings}/date=D")]
  PQ --> LOAD[load_warehouse]
  LOAD --> RAWT[(raw.*)]
  RAWT --> STG[staging] --> INT[intermediate] --> MARTS[marts]
  MARTS --> PUB[publish]
  PUB --> SERV[("Postgres serving.*")]
  SERV --> API[Spring Boot API] --> WEB[Angular via nginx]
```

## dbt models

| Layer | Models | Rule |
|---|---|---|
| staging | stg_facts, stg_companies, stg_former_names, stg_filings | latest download per CIK; exact duplicates dropped; impossible facts (end after filed) dropped |
| intermediate | int_facts_mapped | periodic forms only; highest-priority tag per company, metric and period (seed `metric_tag_map`) |
| | int_fiscal_calendar | fiscal year ends from actual 12-month facts, nominal MMDD ± 7 days outside them |
| | int_durations, int_instants | durations by length (quarter, half, nine months, year); one start date per filing and period |
| | int_quarters_ytd, int_quarters_q123, int_quarters | direct quarter first; Q2 = H1 − Q1, Q3 = 9M − H1; Q4 = FY − ΣQ (additive only); every version point-in-time (`asof_combine`) |
| | int_annual, int_financials_base, int_metric_derived | annual values; derived gross profit and total liabilities |
| marts | fct_financials_history | every version; canonical period end per fiscal period |
| | fct_financials | latest filed wins; restated, first_reported_value |
| | dim_company (SCD2), dim_metric, mart_company_quarterly, mart_coverage, mart_companies, mart_latest_annual, mart_data_quality | |

## Publish (one transaction)

1. Drop leftover `serving.*__new` / `*__old` tables from a killed run.
2. For each table: `CREATE TABLE serving.T__new (LIKE serving.T INCLUDING ALL)`, then stream the mart rows in with COPY.
3. Verify the row count and the sums of numeric columns against the warehouse; any mismatch aborts.
4. `BEGIN; SET LOCAL lock_timeout = '200ms'; LOCK TABLE <all> IN ACCESS EXCLUSIVE MODE;` rename T → T__old and
   T__new → T for all tables, drop T__old, restore the Flyway index names, insert the publish_log row, `COMMIT`.
   If the locks are not granted within 200 ms (below Postgres's deadlock_timeout) the swap rolls back and retries, so a
   reader is never chosen as a deadlock victim (DECISIONS.md D-022).

## AWS

```mermaid
flowchart TD
  U((Users)) -->|HTTPS| ALB[ALB + ACM]
  ALB -->|8081 only| WEBT
  subgraph VPC["VPC: 2 public subnets, no NAT"]
    subgraph WEBT["Fargate task: web (0.5 vCPU, 1 GB)"]
      NGX[nginx :8081] --> APIC[API :8080]
    end
    PIPE["Fargate task: pipeline (1 vCPU, 2 GB)<br/>run_once.sh = airflow dags test"]
    RDS[(RDS PostgreSQL 18<br/>db.t4g.micro, private)]
  end
  APIC --> RDS
  PIPE --> RDS
  PIPE --> S3[(S3 data bucket)]
  PIPE --> SECX[SEC EDGAR]
  EB[EventBridge Scheduler 06:00 UTC] --> PIPE
  GH[GitHub Actions] -->|OIDC role| ECR[ECR] & ECS[ECS deploy]
  SM[Secrets Manager] -.-> APIC & PIPE
```
