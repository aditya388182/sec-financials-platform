package io.github.aditya388182.secfin.repository;

import io.github.aditya388182.secfin.domain.Models.ValueRow;
import io.github.aditya388182.secfin.domain.Models.VersionRow;
import java.time.LocalDate;
import java.util.Collection;
import java.util.List;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** serving.financials (latest values) and serving.financials_history (every version, for as_of and history). */
@Repository
public class FinancialsRepository {

    private final JdbcClient jdbc;

    public FinancialsRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    /** Latest filed values. Index: financials primary key (cik, period_type, metric, period_end). */
    public List<ValueRow> latest(int cik, String periodType, Collection<String> metrics, LocalDate from, LocalDate to) {
        String sql = """
                select metric, period_type, fiscal_year, fiscal_quarter, fiscal_label, period_start, period_end, value,
                       accn, form, filed, tag_used, derived, derivation, restated, first_reported_value, version_count
                from serving.financials
                where cik = :cik and period_type = :pt and metric in (:metrics)
                """ + range("") + " order by metric, period_end";
        return bind(jdbc.sql(sql), cik, periodType, metrics, from, to).query(ValueRow.class).list();
    }

    /**
     * Point in time: the latest version filed on or before asOf, per metric and period end; restated and
     * first_reported_value are computed from the versions known by then. Index: financials_history_asof_idx.
     */
    public List<ValueRow> asOf(int cik, String periodType, Collection<String> metrics, LocalDate from, LocalDate to,
            LocalDate asOf) {
        String filter = "cik = :cik and period_type = :pt and metric in (:metrics) and filed <= :asOf" + range("");
        String sql = """
                with known as (
                    select * from serving.financials_history where %s
                ),
                latest as (
                    select distinct on (metric, period_end) *
                    from known order by metric, period_end, filed desc, accn desc
                ),
                agg as (
                    select metric, period_end, count(*) as n, min(value) as mn, max(value) as mx,
                           (array_agg(value order by filed, accn))[1] as first_value
                    from known group by metric, period_end
                )
                select l.metric, l.period_type, l.fiscal_year, l.fiscal_quarter, l.fiscal_label, l.period_start,
                       l.period_end, l.value, l.accn, l.form, l.filed, l.tag_used, l.derived, l.derivation,
                       coalesce(a.mn <> a.mx, false) as restated, a.first_value as first_reported_value,
                       a.n as version_count
                from latest l join agg a on a.metric = l.metric and a.period_end = l.period_end
                order by l.metric, l.period_end
                """.formatted(filter);
        return bind(jdbc.sql(sql), cik, periodType, metrics, from, to).param("asOf", asOf)
                .query(ValueRow.class).list();
    }

    /** Every version of one value, oldest first. Index: financials_history primary key. */
    public List<VersionRow> history(int cik, String periodType, String metric, LocalDate periodEnd) {
        return jdbc.sql("""
                select period_end, reported_period_end, fiscal_label, value, accn, form, filed, tag_used, derived,
                       derivation
                from serving.financials_history
                where cik = :cik and period_type = :pt and metric = :metric and period_end = :pe
                order by filed, accn
                """).param("cik", cik).param("pt", periodType).param("metric", metric).param("pe", periodEnd)
                .query(VersionRow.class).list();
    }

    private static String range(String alias) {
        return " and (cast(:from as date) is null or " + alias + "period_end >= :from)"
                + " and (cast(:to as date) is null or " + alias + "period_end <= :to)";
    }

    private static JdbcClient.StatementSpec bind(JdbcClient.StatementSpec spec, int cik, String pt,
            Collection<String> metrics, LocalDate from, LocalDate to) {
        return spec.param("cik", cik).param("pt", pt).param("metrics", metrics).param("from", from).param("to", to);
    }
}
