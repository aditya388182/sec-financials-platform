package io.github.aditya388182.secfin.repository;

import io.github.aditya388182.secfin.domain.Models.CoverageRow;
import io.github.aditya388182.secfin.domain.Models.MetricRow;
import io.github.aditya388182.secfin.domain.Models.PublishRow;
import io.github.aditya388182.secfin.domain.Models.RunRow;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.json.JsonMapper;

/** serving.metrics, serving.coverage, serving.publish_log and pipeline.runs. */
@Repository
public class ReferenceRepository {

    private static final TypeReference<Map<String, Object>> MAP = new TypeReference<>() {};

    private final JdbcClient jdbc;
    private final JsonMapper json;

    public ReferenceRepository(JdbcClient jdbc, JsonMapper json) {
        this.jdbc = jdbc;
        this.json = json;
    }

    /** Primary key scan of a 12-row table. */
    public List<MetricRow> metrics() {
        return jdbc.sql("""
                select metric, label, unit, period_type, additive, description, sort_order
                from serving.metrics order by sort_order
                """).query(MetricRow.class).list();
    }

    /** Aggregates serving.coverage (index coverage_metric_idx); tables in canonical lock order (metrics, coverage). */
    public List<CoverageRow> coverageByMetric() {
        return jdbc.sql("""
                select m.metric, count(c.cik) as companies, coalesce(sum(c.quarters_present), 0) as present,
                       coalesce(sum(c.quarters_expected), 0) as expected,
                       coalesce(sum(c.derived_quarters), 0) as derived_quarters,
                       coalesce(sum(case when c.tag_switched then 1 else 0 end), 0) as tag_switches
                from serving.metrics m left join serving.coverage c on c.metric = m.metric
                group by m.metric, m.sort_order order by m.sort_order
                """).query(CoverageRow.class).list();
    }

    /** Primary key (publish_id desc). */
    public Optional<Long> currentPublishId() {
        return jdbc.sql("select max(publish_id) from serving.publish_log").query(Long.class).optional();
    }

    public Optional<PublishRow> latestPublish() {
        return jdbc.sql("""
                select publish_id, run_id, published_at, row_counts::text, dbt_summary::text, coverage_summary::text,
                       warehouse_target, git_commit
                from serving.publish_log order by publish_id desc limit 1
                """).query((rs, i) -> new PublishRow(rs.getLong(1), rs.getString(2), instant(rs, 3), map(rs, 4),
                map(rs, 5), map(rs, 6), rs.getString(7), rs.getString(8))).optional();
    }

    /** Index runs_started_at_idx. */
    public List<RunRow> recentRuns(int limit) {
        return jdbc.sql("""
                select run_id, logical_date, mode, status, started_at, finished_at, task_timings::text, changed_ciks,
                       requests, retries, http_429, row_counts::text, publish_id, error
                from pipeline.runs order by started_at desc limit :limit
                """).param("limit", limit).query((rs, i) -> new RunRow(rs.getString(1),
                rs.getObject(2, java.time.LocalDate.class), rs.getString(3), rs.getString(4), instant(rs, 5),
                instant(rs, 6), map(rs, 7), (Integer) rs.getObject(8), (Integer) rs.getObject(9),
                (Integer) rs.getObject(10), (Integer) rs.getObject(11), map(rs, 12), (Long) rs.getObject(13),
                rs.getString(14))).list();
    }

    private Map<String, Object> map(ResultSet rs, int col) throws SQLException {
        String s = rs.getString(col);
        return s == null ? null : json.readValue(s, MAP);
    }

    private static Instant instant(ResultSet rs, int col) throws SQLException {
        Timestamp t = rs.getTimestamp(col);
        return t == null ? null : t.toInstant();
    }
}
