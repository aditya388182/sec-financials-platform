"""sec_financials_daily: SEC EDGAR -> lake -> warehouse -> dbt -> Postgres serving (SPEC 8.1).

detect_new_filings -> changes_found (short-circuit) -> extract_companyfacts (mapped, 50 CIKs per batch)
  -> flatten_to_parquet -> load_warehouse -> dbt_build -> coverage_report -> publish -> record_run
record_run always runs: it records "no new filings" or the published run, and only then moves pipeline.filing_state.
"""

from __future__ import annotations

import datetime as dt
import functools
import logging
import os
import time
from collections.abc import Callable
from typing import Any

from airflow.sdk import Param, dag, get_current_context, task

log = logging.getLogger("secfin.dag")


def _settings() -> Any:
    from dataclasses import replace

    from secfin_pipeline.settings import Settings

    s = Settings.from_env()
    params = get_current_context()["params"]
    return replace(s, warehouse=params.get("warehouse") or s.warehouse)


def _ids() -> tuple[str, dt.date]:
    ctx = get_current_context()
    logical = ctx.get("logical_date") or ctx["dag_run"].run_after
    return ctx["run_id"], logical.date()


def _maybe_fail(task_id: str) -> None:
    """Failure injection for the retry demo: params.inject_failure = <task id>."""
    if get_current_context()["params"].get("inject_failure") == task_id:
        raise RuntimeError(f"injected failure in {task_id} (params.inject_failure)")


def _ensure_run() -> None:
    from secfin_pipeline import state as st

    settings = _settings()
    run_id, logical = _ids()
    mode = "backfill" if get_current_context()["params"].get("backfill") else "daily"
    st.ensure_run(settings.postgres_dsn, run_id, logical, mode, settings.warehouse)


def timed(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Record each task's duration and status in pipeline.runs.task_timings."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        from secfin_pipeline import state as st

        ctx = get_current_context()
        name = ctx["ti"].task_id + (f"[{ctx['ti'].map_index}]" if ctx["ti"].map_index >= 0 else "")
        t0 = time.perf_counter()
        _ensure_run()  # so timings and failures are recorded even before detect_new_filings starts the run
        try:
            _maybe_fail(ctx["ti"].task_id)
            out = fn(*args, **kwargs)
        except Exception:
            st.merge_task_timing(_settings().postgres_dsn, ctx["run_id"], name, time.perf_counter() - t0,
                                 f"failed_try_{ctx['ti'].try_number}")
            raise
        st.merge_task_timing(_settings().postgres_dsn, ctx["run_id"], name, time.perf_counter() - t0, "success")
        return out

    return wrapper


def on_failure(context: dict[str, Any]) -> None:
    """Final failure (after retries): write the error to pipeline.runs and post to ALERT_WEBHOOK_URL when set."""
    from secfin_pipeline import state as st
    from secfin_pipeline.settings import Settings

    settings = Settings.from_env()
    ti = context["ti"]
    err = f"{ti.task_id}: {type(context.get('exception')).__name__}: {context.get('exception')}"[:2000]
    try:
        logical = context.get("logical_date") or context["dag_run"].run_after
        mode = "backfill" if (context.get("params") or {}).get("backfill") else "daily"
        st.ensure_run(settings.postgres_dsn, context["run_id"], logical.date(), mode, settings.warehouse)
        st.finish_run(settings.postgres_dsn, context["run_id"], "failed", error=err)
    except Exception:
        log.exception("could not record failure in pipeline.runs")
    url = os.environ.get("ALERT_WEBHOOK_URL", "").strip()
    if url:
        import httpx

        text = f"sec_financials_daily failed: run {context['run_id']} task {ti.task_id}: {err[:500]}"
        try:  # Discord uses "content", Slack uses "text"; send both keys
            httpx.post(url, json={"content": text, "text": text}, timeout=10)
        except httpx.HTTPError:
            log.exception("alert webhook failed")


SCHEDULE = os.environ.get("SECFIN_DAG_SCHEDULE", "0 6 * * *")


@dag(
    dag_id="sec_financials_daily",
    schedule=None if SCHEDULE in ("", "none", "None") else SCHEDULE,
    start_date=dt.datetime(2026, 11, 1, tzinfo=dt.UTC),
    catchup=False,
    max_active_runs=1,
    default_args={
        "retries": 3,
        "retry_delay": dt.timedelta(minutes=1),
        "retry_exponential_backoff": True,
        "max_retry_delay": dt.timedelta(minutes=10),
        "on_failure_callback": on_failure,
    },
    params={
        "backfill": Param(False, type="boolean", description="mark every CIK changed"),
        "warehouse": Param(os.environ.get("WAREHOUSE", "duckdb"), enum=["duckdb", "snowflake"]),
        "inject_failure": Param("", type="string", description="task id to fail on purpose (retry demo)"),
    },
    tags=["secfin"],
    doc_md=__doc__,
)
def sec_financials_daily() -> None:
    @task
    @timed
    def detect_new_filings() -> list[dict[str, Any]]:
        from secfin_pipeline import state as st
        from secfin_pipeline import steps

        settings = _settings()
        run_id, logical = _ids()
        backfill = bool(get_current_context()["params"]["backfill"])
        st.start_run(settings.postgres_dsn, run_id, logical, "backfill" if backfill else "daily", settings.warehouse)
        summary = steps.step_detect(settings, logical, backfill=backfill)
        get_current_context()["ti"].xcom_push(key="detect", value=summary)
        return [{"batch": i, "ciks": b} for i, b in enumerate(steps.changed_batches(settings, logical))]

    @task.branch
    def changes_found(batches: list[dict[str, Any]]) -> str:
        return "extract_companyfacts" if batches else "record_run"

    @task(max_active_tis_per_dagrun=1)  # batches share the SEC rate budget: one at a time, 8 req/s inside
    @timed
    def extract_companyfacts(batch: dict[str, Any]) -> dict[str, Any]:
        from secfin_pipeline import steps

        _, logical = _ids()
        return steps.step_extract(_settings(), logical, batch["ciks"], batch["batch"])

    @task
    @timed
    def flatten_to_parquet() -> dict[str, Any]:
        from secfin_pipeline import steps

        _, logical = _ids()
        return steps.step_flatten(_settings(), logical)

    @task
    @timed
    def load_warehouse() -> dict[str, Any]:
        from secfin_pipeline import load as ld
        from secfin_pipeline.storage import Lake

        settings = _settings()
        _, logical = _ids()
        lake = Lake(settings)
        rebuild = os.environ.get("LOAD_MODE", "incremental") == "rebuild"
        files = ld.all_files(lake) if rebuild else ld.run_files(lake, logical)
        if settings.warehouse == "snowflake":
            return ld.load_snowflake(files, suspend=False)
        return ld.load_duckdb(settings.duckdb_path, files, rebuild=rebuild)

    @task
    @timed
    def dbt_build() -> dict[str, Any]:
        from secfin_pipeline.dbt_runner import run_dbt

        return run_dbt(_settings(), ["build"])

    @task
    @timed
    def coverage_report() -> dict[str, Any]:
        from secfin_pipeline.coverage import assets_identity, coverage_report

        settings = _settings()
        rep = coverage_report(settings)
        rep["assets_identity"] = assets_identity(settings)
        return rep

    @task
    @timed
    def publish(dbt_summary: dict[str, Any], coverage: dict[str, Any]) -> dict[str, Any]:
        from secfin_pipeline.publish import publish as do_publish

        run_id, _ = _ids()
        cov = {k: coverage[k] for k in ("window", "universe_coverage_pct", "per_metric", "data_quality",
                                        "assets_identity", "companies")}
        res = do_publish(_settings(), run_id, dbt_summary=dbt_summary, coverage_summary=cov)
        return {"publish_id": res["publish_id"], "row_counts": res["row_counts"], "seconds": res["seconds"]}

    @task(trigger_rule="none_failed_min_one_success")
    @timed
    def record_run() -> dict[str, Any]:
        from secfin_pipeline import state as st
        from secfin_pipeline import steps

        settings = _settings()
        run_id, logical = _ids()
        ti = get_current_context()["ti"]
        detect = ti.xcom_pull(task_ids="detect_new_filings", key="detect") or {}
        extracts = ti.xcom_pull(task_ids="extract_companyfacts", default=None) or []
        if isinstance(extracts, dict):
            extracts = [extracts]
        published = ti.xcom_pull(task_ids="publish", default=None)
        dbt_summary = ti.xcom_pull(task_ids="dbt_build", default=None)
        flat = ti.xcom_pull(task_ids="flatten_to_parquet", default=None)
        clients = [detect.get("client", {})] + [e.get("client", {}) for e in extracts if e]
        requests = sum(c.get("requests", 0) for c in clients)
        retries = sum(c.get("retries", 0) for c in clients)
        http_429 = sum(c.get("http_429", 0) for c in clients)
        if published:
            state_rows = steps.record_state(settings, logical)  # only after a successful publish
            status = "success"
            rows = {"fact_rows": (flat or {}).get("fact_rows"), "state_rows": state_rows, **published["row_counts"]}
        else:
            status, rows = "no_new_filings", {}
        if settings.warehouse == "snowflake" and os.environ.get("SNOWFLAKE_WAREHOUSE"):
            from secfin_pipeline.load import snowflake_connect, suspend_warehouse

            conn = snowflake_connect()
            try:
                suspend_warehouse(conn.cursor(), os.environ["SNOWFLAKE_WAREHOUSE"])
            finally:
                conn.close()
        st.finish_run(settings.postgres_dsn, run_id, status, changed_ciks=detect.get("changed"), requests=requests,
                      retries=retries, http_429=http_429, row_counts=rows, dbt_summary=dbt_summary,
                      publish_id=(published or {}).get("publish_id"))
        return {"status": status, "requests": requests}

    batches = detect_new_filings()
    branch = changes_found(batches)
    extracted = extract_companyfacts.expand(batch=batches)
    flat = flatten_to_parquet()
    loaded = load_warehouse()
    built = dbt_build()
    cov = coverage_report()
    pub = publish(built, cov)
    done = record_run()
    branch >> [extracted, done]
    extracted >> flat >> loaded >> built >> cov >> pub >> done


sec_financials_daily()
