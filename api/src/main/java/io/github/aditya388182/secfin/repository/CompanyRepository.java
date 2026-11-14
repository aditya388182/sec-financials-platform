package io.github.aditya388182.secfin.repository;

import io.github.aditya388182.secfin.domain.Models.CompanyCoverageRow;
import io.github.aditya388182.secfin.domain.Models.CompanyRow;
import io.github.aditya388182.secfin.domain.Models.NameRow;
import java.util.List;
import java.util.Optional;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** serving.companies, serving.company_names, serving.coverage. Each query matches an index in V2__serving.sql. */
@Repository
public class CompanyRepository {

    private static final String COLUMNS = "cik, ticker, name, exchange, sic, sic_description, sic2, fiscal_year_end, "
            + "first_period_end, last_period_end, last_filed, values_count, coverage_pct";

    private final JdbcClient jdbc;

    public CompanyRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    /**
     * Prefix search on ticker and name, keyset-paged on (name, cik).
     * Indexes: companies_lower_ticker_prefix_idx, companies_lower_name_idx (text_pattern_ops), companies_name_cik_idx.
     */
    public List<CompanyRow> search(String prefix, String afterName, Integer afterCik, int limit) {
        StringBuilder sql = new StringBuilder("select " + COLUMNS + " from serving.companies where true");
        boolean hasPrefix = prefix != null && !prefix.isEmpty();
        if (hasPrefix) {
            sql.append(" and (lower(ticker) like :p or lower(name) like :p)");
        }
        if (afterName != null) {
            sql.append(" and (name, cik) > (:an, :ac)");
        }
        sql.append(" order by name, cik limit :limit");
        var spec = jdbc.sql(sql.toString()).param("limit", limit);
        if (hasPrefix) {
            spec = spec.param("p", escapeLike(prefix.toLowerCase()) + "%");
        }
        if (afterName != null) {
            spec = spec.param("an", afterName).param("ac", afterCik);
        }
        return spec.query(CompanyRow.class).list();
    }

    /** Index: companies_lower_ticker_idx. */
    public Optional<CompanyRow> findByTicker(String ticker) {
        return jdbc.sql("select " + COLUMNS + " from serving.companies where lower(ticker) = lower(:t)")
                .param("t", ticker).query(CompanyRow.class).optional();
    }

    /** Primary key. */
    public Optional<CompanyRow> findByCik(int cik) {
        return jdbc.sql("select " + COLUMNS + " from serving.companies where cik = :cik")
                .param("cik", cik).query(CompanyRow.class).optional();
    }

    /** Index: company_names_cik_from_idx. */
    public List<NameRow> names(int cik) {
        return jdbc.sql("""
                select name, valid_from, valid_to, is_current as current, source
                from serving.company_names where cik = :cik order by valid_from, name
                """).param("cik", cik).query(NameRow.class).list();
    }

    /** Primary key (cik, metric). */
    public List<CompanyCoverageRow> coverage(int cik) {
        return jdbc.sql("""
                select metric, quarters_present, quarters_expected, coverage_pct, tags_used, tag_switched
                from serving.coverage where cik = :cik order by metric
                """).param("cik", cik).query(CompanyCoverageRow.class).list();
    }

    static String escapeLike(String s) {
        return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_");
    }
}
