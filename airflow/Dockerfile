# Pipeline image: Airflow 3.3.2 (Python 3.12) + secfin_pipeline (installed with Airflow's constraints) + dbt in its own
# virtualenv (dbt and Airflow pin conflicting dependencies). Build context: repository root.
FROM apache/airflow:3.3.2-python3.12@sha256:9df9c8be4096b9cc626bd7cb1f2b8c712eef66c59c615f8c7e6200871ca10bd1

USER root
COPY dbt/requirements.lock /tmp/dbt-requirements.lock
RUN python3 -m venv /opt/dbt-venv \
 && /opt/dbt-venv/bin/pip install --no-cache-dir -q -r /tmp/dbt-requirements.lock \
 && rm /tmp/dbt-requirements.lock \
 && mkdir -p /opt/secfin/data /opt/secfin/warehouse /opt/secfin/results \
 && chown -R airflow:0 /opt/secfin

USER airflow
COPY --chown=airflow:0 airflow/constraints-3.3.2-python3.12.txt /opt/secfin/constraints.txt
COPY --chown=airflow:0 pipeline/pyproject.toml /opt/secfin/pipeline/
COPY --chown=airflow:0 pipeline/src /opt/secfin/pipeline/src
RUN pip install --no-cache-dir -q "/opt/secfin/pipeline[snowflake]" --constraint /opt/secfin/constraints.txt

COPY --chown=airflow:0 dbt /opt/secfin/dbt
COPY --chown=airflow:0 pipeline/universe/universe.csv /opt/secfin/universe/universe.csv
COPY --chown=airflow:0 data/fixtures /opt/secfin/fixtures
COPY --chown=airflow:0 airflow/dags /opt/airflow/dags
COPY --chown=airflow:0 --chmod=0755 airflow/run_once.sh /opt/secfin/run_once.sh

ARG GIT_COMMIT=unknown
ENV GIT_COMMIT=${GIT_COMMIT} \
    GIT_DIRTY=false \
    DBT_BIN=/opt/dbt-venv/bin/dbt \
    DBT_PROJECT_DIR=/opt/secfin/dbt \
    UNIVERSE_CSV=/opt/secfin/universe/universe.csv \
    LOCAL_DATA_DIR=/opt/secfin/data \
    DUCKDB_PATH=/opt/secfin/warehouse/secfin.duckdb \
    RESULTS_DIR=/opt/secfin/results \
    AIRFLOW__CORE__LOAD_EXAMPLES=False \
    AIRFLOW__CORE__EXECUTOR=LocalExecutor

HEALTHCHECK --interval=30s --timeout=10s --retries=5 CMD airflow jobs check --local || exit 1
