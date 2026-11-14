package io.github.aditya388182.secfin.repository;

import io.github.aditya388182.secfin.domain.Models.ScreenerRow;
import java.math.BigDecimal;
import java.util.List;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** serving.latest_annual, keyset-paged on (value desc, cik). Indexes: latest_annual_screener[_sic2]_idx. */
@Repository
public class ScreenerRepository {

    private final JdbcClient jdbc;

    public ScreenerRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    public List<ScreenerRow> page(String metric, BigDecimal min, BigDecimal max, String sic2, BigDecimal afterValue,
            Integer afterCik, int limit) {
        StringBuilder sql = new StringBuilder("""
                select cik, ticker, name, metric, value, fiscal_label, period_end, derived, sic2
                from serving.latest_annual where metric = :metric""");
        if (min != null) {
            sql.append(" and value >= :min");
        }
        if (max != null) {
            sql.append(" and value <= :max");
        }
        if (sic2 != null) {
            sql.append(" and sic2 = :sic2");
        }
        if (afterValue != null) {
            sql.append(" and (value < :av or (value = :av and cik > :ac))");
        }
        sql.append(" order by value desc, cik limit :limit");
        var spec = jdbc.sql(sql.toString()).param("metric", metric).param("limit", limit);
        if (min != null) {
            spec = spec.param("min", min);
        }
        if (max != null) {
            spec = spec.param("max", max);
        }
        if (sic2 != null) {
            spec = spec.param("sic2", sic2);
        }
        if (afterValue != null) {
            spec = spec.param("av", afterValue).param("ac", afterCik);
        }
        return spec.query(ScreenerRow.class).list();
    }
}
