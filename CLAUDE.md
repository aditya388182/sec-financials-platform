# CLAUDE.md: sec-financials-platform

**Project:** a daily SEC EDGAR pipeline (Airflow, dbt, Snowflake/DuckDB) publishing to Postgres, served by a Spring Boot API and an Angular app, deployed to ECS Fargate with Terraform. SPEC.md is the source of truth. Work phase by phase and run each phase's Check.

## Stack (do not swap any of these; the resume names them)
| Part | Stack |
|---|---|
| Pipeline | Python 3.12, uv, httpx, pyarrow, boto3; Airflow 3.x (LocalExecutor); dbt Core with dbt-duckdb and dbt-snowflake; DuckDB; Snowflake |
| Serving | PostgreSQL (schemas `serving`, `pipeline`, `app`), owned by Flyway |
| API | Java 21, Spring Boot 4.x, Maven wrapper, Spring Web MVC, Spring Data JDBC + JdbcClient, Flyway, Caffeine, Bucket4j, springdoc-openapi, Actuator, Micrometer |
| Frontend | Angular (current stable major), standalone components and signals, Angular Material, RxJS, Chart.js through our own wrapper, openapi-typescript |
| Tests | pytest, respx, moto; dbt tests and unit tests; JUnit 5, Mockito, Testcontainers, jqwik, ArchUnit, JaCoCo; Angular CLI default runner; Cypress + cypress-axe; Gatling |
| Deploy | Docker (multi-stage, non-root, pinned by digest), AWS ECS Fargate, ALB, RDS, ECR, EventBridge Scheduler, Secrets Manager, Terraform, GitHub Actions with OIDC |
| Local S3 | moto server in Docker Compose (MinIO no longer ships free images) |

## Honesty of results (most important)
- Every number in the README, `results/`, the app or DONE.md comes from code output. Never type, round up or estimate a result.
- "About 500 companies", "12 metrics" and "8 requests per second" are scope. Measured values come from `results/*.json`.
- `results/*.json` include `commit`, `dirty`, `generated_at_utc` and `command`. `make bullets` fills the resume bullets and prints MISSING for absent keys.
- Never tune a rule (tag priority, period windows, tolerances) to make a test or a cross-check pass. If data contradicts a rule, record the evidence in DECISIONS.md and change the rule openly.
- Report coverage gaps, mismatches and failures as found.

## Stop and record instead of guessing
- A spec fact turns out wrong (an SEC field, a library API, a version incompatibility, AWS behavior): show the evidence in DECISIONS.md, update SPEC.md, continue with the corrected rule.
- A step needs my AWS console, DNS, GitHub settings, Snowflake account or secrets: list it in BLOCKERS.md with exact clicks and values, skip it, keep going with everything else.

## Safety rules
- Never push, never run `terraform apply`/`destroy`/`import`, never create cloud resources, never call AWS with real credentials.
- SEC: always send `SEC_USER_AGENT`, never exceed 8 requests/s, never log or print the User-Agent or any secret. Tests use recorded fixtures; only tests marked `live` call SEC.
- Never read, print or commit `.env`, `~/.snowflake/*` or any key. Code reads secrets from the environment.
- Deleting files: never chain `rm` with other commands. Use `make clean` targets, `git clean` for build output, or one `rm` of explicit paths inside this repo per command.

## Code rules
**Python:** type hints on public functions; ruff clean; structured JSON logs; exact decimals for financial values (never floats); settings from env.

**dbt:** no adapter-specific SQL in models (cross-database macros or `adapter.dispatch` with both implementations); every model documented in YAML with tests on keys; seeds for rules that are data.

**Java:**
- constructor injection only; controllers → services → repositories (ArchUnit enforces it)
- records for DTOs; no entity leaks into responses
- RFC 9457 Problem Details for every error; never a stack trace
- explicit SQL in repositories; every query has a matching index
- virtual threads on; structured JSON logs with a request id

**Angular:** strict TypeScript, no `any`; API types only from the generated schema (`make contract` shows no diff); every error shown to the user; inputs labelled; cypress-axe clean.

**Docker:** multi-stage, non-root, pinned base images, healthchecks, ports bound to 127.0.0.1 in compose.

**Terraform:** pinned versions; `fmt`, `validate`, tflint and trivy clean; least-privilege IAM; no secrets in `.tf`, variables files or outputs.

**Dependencies:** exact versions in `VERSIONS.md` and lockfiles (`uv.lock`, `package-lock.json`, Maven versions in `pom.xml`).

## Definition of done for a phase
1. Tests pass. Show the real output.
2. The phase's Check from SPEC.md has been run and its output shown.
3. Nothing left as TODO without a note in SPEC.md or BLOCKERS.md.
4. PROGRESS.md updated; committed with a message naming the phase.

## Commands (keep `make help` current)
- `make dev` / `make dev-down`: compose stack with the fixture published
- `make universe`, `make backfill`, `make run-daily DATE=…`, `make airflow-up`
- `make dbt` (build on DuckDB), `make publish`
- `make test`, `make test-live`, `make e2e`, `make load` (Gatling), `make lint`, `make contract`
- `make results`, `make readme`, `make bullets`
- `make infra-validate` (fmt, validate, tflint, trivy); `make infra-up` / `make infra-down` are for me only

## Working style
- Plan before anything touching more than one file. One phase at a time.
- Keep PROGRESS.md (what was done, Check output, next), DECISIONS.md (every judgement call with its reason) and BLOCKERS.md (what needs me) current.
- After each phase, list in PROGRESS.md what I should understand well enough to explain in an interview.
