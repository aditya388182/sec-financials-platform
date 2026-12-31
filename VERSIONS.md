# VERSIONS.md

Pinned 2026-11-14. Rule (SPEC Phase 0): each version was released **on or before 2026-10-31** (at least 14 days
before the build). Release dates were read from the source listed (npm `time`, PyPI upload time, Maven Central
`Last-Modified`, GitHub release `published_at`, vendor release pages). Lockfiles hold the full dependency trees:
`pipeline/uv.lock`, `web/package-lock.json`, `api/pom.xml`, `infra/**/.terraform.lock.hcl`.

## Box toolchain (installed by `scripts/install_toolchain.sh`)
| Tool | Version | Released | Source |
|---|---|---|---|
| Eclipse Temurin JDK | 21.0.13+9 | 2026-10-22 | api.adoptium.net |
| Node.js (LTS "Krypton") | 24.22.1 | 2026-10-20 | nodejs.org/dist/index.json |
| npm (bundled with Node) | 11.19.1 | with Node | nodejs.org |
| uv | 0.13.6 | 2026-10-27 | github.com/astral-sh/uv releases |
| Python | 3.12.16 | 2026-10-25 | python.org (installed through `uv python install`) |
| Terraform | 1.17.1 | 2026-10-28 | github.com/hashicorp/terraform releases |
| tflint | 0.65.0 | 2026-10-22 | github.com/terraform-linters/tflint releases |
| tflint-ruleset-aws | 0.50.0 | 2026-10-23 | github.com/terraform-linters/tflint-ruleset-aws |
| trivy | 0.76.1 | 2026-10-21 | github.com/aquasecurity/trivy releases |
| Docker / Compose | 29.9.3 / 5.7.1 | preinstalled on the box | `docker --version` |

## Pipeline (Python 3.12, `pipeline/pyproject.toml`)
Runtime pins equal the versions in Airflow's constraints file so the package installs unchanged into the Airflow image.
| Package | Version | Released | Note |
|---|---|---|---|
| apache-airflow | 3.3.2 | 2026-09-17 | latest 3.x before the cutoff (3.4.0 is 2026-11-06, too new) |
| Airflow constraints | `constraints-3.3.2/constraints-3.12.txt` | with 3.3.2 | raw.githubusercontent.com/apache/airflow |
| httpx | 0.28.1 | 2024-12-06 | = constraints |
| pyarrow | 25.0.1 | 2026-08-10 | = constraints (26.0.0 exists; constraints win) |
| boto3 | 1.43.75 | 2026-08-19 | = constraints |
| psycopg[binary] | 3.3.5 | 2026-08-31 | = constraints |
| duckdb | 1.5.6 | 2026-09-28 | 2.0.0 (2026-10-21) skipped: a new major, dbt-duckdb support unproven (DECISIONS D-008) |
| dbt-core | 1.12.6 | 2026-10-14 | separate venv |
| dbt-duckdb | 1.11.1 | 2026-10-26 | |
| dbt-snowflake | 1.12.4 | 2026-10-22 | |
| dbt-bigquery | 1.12.1 | 2026-09-15 | own lock, `dbt/requirements-bigquery.lock` (resolves google-cloud-bigquery 3.47.0, 2026-10-29) |
| google-cloud-bigquery | 3.45.0 | 2026-09-03 | pipeline extra `bigquery`, = constraints |
| pytest | 9.2.0 | 2026-10-27 | |
| respx | 0.23.1 | 2026-04-08 | |
| moto[server,s3] | 5.2.5 | 2026-10-27 | also the `motoserver/moto:5.2.5` image |
| ruff | 0.17.3 | 2026-10-27 | |
| jsonschema | 4.26.0 | 2026-01-07 | live contract test |
| testcontainers | 4.15.0 | 2026-07-24 | Postgres for pipeline tests |
| hatchling | 1.32.4 | 2026-09-20 | build backend |

## API (Java 21, `api/pom.xml`)
| Artifact | Version | Released | Note |
|---|---|---|---|
| Spring Boot (parent / BOM) | 4.1.2 | 2026-10-22 | latest 4.x patch |
| Spring Framework | 7.0.10 | managed by Boot 4.1.2 | |
| springdoc-openapi-starter-webmvc-ui | 3.2.0 | 2026-10-24 | built against Boot 4.1.2 |
| Flyway | 12.4.0 | managed by Boot 4.1.2 | |
| Caffeine | 3.2.4 | managed by Boot 4.1.2 | |
| PostgreSQL JDBC | 42.7.14 | managed by Boot 4.1.2 | |
| Testcontainers (Java) | 2.0.5 | managed by Boot 4.1.2 | |
| JUnit Jupiter | 6.0.3 | managed by Boot 4.1.2 | |
| Mockito | 5.23.0 | managed by Boot 4.1.2 | |
| Micrometer | 1.17.2 | managed by Boot 4.1.2 | |
| Bucket4j (`bucket4j_jdk17-core`) | 8.21.0 | 2026-10-02 | 8.22.0 is 2026-11-03, too new |
| jqwik | 1.10.2 | 2026-10-10 | |
| ArchUnit (`archunit-junit5`) | 1.5.1 | 2026-09-25 | |
| Gatling (`gatling-charts-highcharts`) | 3.16.0 | 2026-09-29 | |
| gatling-maven-plugin | 4.21.12 | 2026-09-07 | |
| JaCoCo maven plugin | 0.8.16 | 2026-10-26 | |
| Apache Maven (wrapper distribution) | 3.9.16 | 2026-05-13 | stable 3.9 line chosen over 3.10.0 |
| Maven Wrapper | 3.3.4 | 2025-09-08 | |

## Web (`web/package.json`; exact versions, `package-lock.json`)
| Package | Version | Released | Note |
|---|---|---|---|
| @angular/core (and the framework packages) | 22.2.4 | 2026-10-29 | current major 22 |
| @angular/cli, @angular/build | 22.2.5 | 2026-10-28 | |
| @angular/material, @angular/cdk | 22.2.5 | 2026-10-28 | |
| TypeScript | 6.0.3 | 2026-04-16 | Angular 22.2 requires `>=6.0 <6.1` |
| RxJS | 7.8.2 | 2025-02-22 | |
| Chart.js | 4.6.1 | 2026-10-22 | wrapped by our own component |
| openapi-typescript | 7.13.0 | 2026-02-11 | |
| Cypress | 16.2.1 | 2026-10-28 | |
| cypress-axe | 1.7.0 | 2025-08-29 | |
| axe-core | 4.14.0 | 2026-10-05 | |
| angular-eslint | 22.6.0 | 2026-10-11 | |
| Unit test runner | Angular CLI default (Vitest through `@angular/build:unit-test`) | | exact version in the lockfile |

## Containers (pinned by digest in Dockerfiles and compose)
| Image | Tag | Digest |
|---|---|---|
| PostgreSQL | `postgres:18.6-alpine3.24` | `sha256:9ba53c7d41ea093baf5c1ba635ba5434c4f979880527d49bb7d9237d3193085b` |
| nginx (non-root) | `nginxinc/nginx-unprivileged:1.30.6-alpine3.24` | `sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03` |
| JRE runtime | `eclipse-temurin:21.0.13_9-jre-noble` | `sha256:0d57a8e90c2bb844c5a8e1b2b71e11eff06dad7edcfd803cd21ed4ae203b2515` |
| JDK build | `eclipse-temurin:21.0.13_9-jdk-noble` | `sha256:06c1f157dacf6b68198bd9a4186dd4c34ef24e65d7bbbe2a0cf8e62571ad38c9` |
| Node build | `node:24.22.1-alpine3.24` | `sha256:06d7adf3e0ef61a13f1d28682726366f97a15aa1888c934d3ecec86c33918b53` |
| Airflow | `apache/airflow:3.3.2-python3.12` | `sha256:9df9c8be4096b9cc626bd7cb1f2b8c712eef66c59c615f8c7e6200871ca10bd1` |
| moto server | `motoserver/moto:5.2.5` | `sha256:59a1965d845249b04def37a0e2565f9cc6c44543cb89b68e90f28f344b3b0d1a` |
| Flyway CLI (dev migrations) | `flyway/flyway:12.4.0-alpine` | `sha256:b43c3d9b7227687682a9124451ac3dbc9b0003eca65290ad1dcda760345bc680` |

nginx 1.30.6 is the stable line (released 2026-10-14, nginx.org CHANGES-1.30).

## Database and cloud
| Item | Version | Note |
|---|---|---|
| PostgreSQL major | 18 (18.6 locally) | newest major on postgresql.org (no 19 yet); RDS supports 18. 18.7 (2026-11-12) is too new |
| Terraform AWS provider | 6.71.0 | released 2026-10-28 |
