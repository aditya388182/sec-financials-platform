package io.github.aditya388182.secfin.integration;

import static org.assertj.core.api.Assertions.assertThat;

import io.github.aditya388182.secfin.config.SecfinProperties;
import io.github.aditya388182.secfin.repository.CompanyRepository;
import io.github.aditya388182.secfin.repository.ScreenerRepository;
import io.github.aditya388182.secfin.service.CompanyService;
import io.github.aditya388182.secfin.service.CursorCodec;
import io.github.aditya388182.secfin.service.MetricService;
import io.github.aditya388182.secfin.service.ScreenerService;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import net.jqwik.api.Arbitraries;
import net.jqwik.api.Arbitrary;
import net.jqwik.api.ForAll;
import net.jqwik.api.Property;
import net.jqwik.api.Provide;
import net.jqwik.api.constraints.IntRange;
import net.jqwik.api.lifecycle.AfterContainer;
import net.jqwik.api.lifecycle.BeforeContainer;
import org.flywaydb.core.Flyway;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.jdbc.datasource.SimpleDriverDataSource;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

/**
 * Property: paging through companies (keyset on name, cik) and the screener (keyset on value desc, cik) with random
 * data (many duplicate names and values) and random page sizes returns every row exactly once, in the database's
 * own order: no gaps, no duplicates.
 */
class KeysetPagingProperties {

    record Row(String name, int valueBucket) {}

    static PostgreSQLContainer pg;
    static JdbcClient jdbc;
    static CompanyService companies;
    static ScreenerService screener;

    @BeforeContainer
    static void start() {
        pg = new PostgreSQLContainer(DockerImageName.parse(ApiIntegrationTest.IMAGE).asCompatibleSubstituteFor("postgres"));
        pg.start();
        var ds = new SimpleDriverDataSource(new org.postgresql.Driver(), pg.getJdbcUrl(), pg.getUsername(), pg.getPassword());
        Flyway.configure().dataSource(ds).locations("classpath:db/migration").load().migrate();
        jdbc = JdbcClient.create(ds);
        var props = new SecfinProperties("x", 30000, "prop-secret", "salt",
                new SecfinProperties.RateLimit(60, 600, 3), List.of());
        CursorCodec codec = new CursorCodec(props);
        companies = new CompanyService(new CompanyRepository(jdbc), codec);
        jdbc.sql("insert into serving.metrics values ('revenue','Revenue','USD','duration',true,'d',1)").update();
        MetricService metrics = new MetricService(new io.github.aditya388182.secfin.repository.ReferenceRepository(jdbc,
                tools.jackson.databind.json.JsonMapper.builder().build()));
        screener = new ScreenerService(new ScreenerRepository(jdbc), metrics, codec);
    }

    @AfterContainer
    static void stop() {
        pg.stop();
    }

    @Provide
    Arbitrary<List<Row>> rows() {
        Arbitrary<String> names = Arbitraries.of("Acme", "acme", "Beta Corp", "Beta, Inc.", "Zeta", "Ünïcode", "a", "")
                .flatMap(base -> Arbitraries.strings().withChars("ab ").ofMaxLength(2).map(s -> base + s));
        return Arbitraries.integers().between(0, 5).flatMap(v -> names.map(n -> new Row(n, v)))
                .list().ofMinSize(0).ofMaxSize(120);
    }

    private void load(List<Row> rows) {
        jdbc.sql("truncate serving.companies, serving.latest_annual").update();
        for (int i = 0; i < rows.size(); i++) {
            Row r = rows.get(i);
            int cik = 1000 + i * 7 % 997 + i * 1000;
            jdbc.sql("insert into serving.companies (cik, ticker, name, values_count, coverage_pct) values (?,?,?,0,0)")
                    .params(cik, "T" + i, r.name()).update();
            jdbc.sql("""
                    insert into serving.latest_annual (cik, metric, fiscal_year, fiscal_label, period_end, value, derived,
                      accn, filed, ticker, name) values (?, 'revenue', 2025, 'FY2025', date '2025-12-31', ?, false, 'a',
                      date '2026-02-01', ?, ?)""")
                    .params(cik, BigDecimal.valueOf(r.valueBucket() * 1000L, 1), "T" + i, r.name()).update();
        }
    }

    @Property(tries = 60)
    void companyPagesHaveNoGapsOrDuplicates(@ForAll("rows") List<Row> rows, @ForAll @IntRange(min = 1, max = 50) int size) {
        load(rows);
        List<Integer> expected = jdbc.sql("select cik from serving.companies order by name, cik").query(Integer.class).list();
        List<Integer> seen = new ArrayList<>();
        String cursor = null;
        int pages = 0;
        do {
            var page = companies.search(null, size, cursor);
            page.items().forEach(c -> seen.add(c.cik()));
            cursor = page.nextCursor();
            assertThat(++pages).isLessThanOrEqualTo(rows.size() + 1);
        } while (cursor != null);
        assertThat(seen).isEqualTo(expected);
    }

    @Property(tries = 60)
    void screenerPagesHaveNoGapsOrDuplicates(@ForAll("rows") List<Row> rows, @ForAll @IntRange(min = 1, max = 50) int size) {
        load(rows);
        List<Integer> expected = jdbc.sql("select cik from serving.latest_annual where metric = 'revenue' order by value desc, cik")
                .query(Integer.class).list();
        List<Integer> seen = new ArrayList<>();
        String cursor = null;
        do {
            var page = screener.page("revenue", null, null, null, size, cursor);
            page.items().forEach(r -> seen.add(r.cik()));
            cursor = page.nextCursor();
        } while (cursor != null);
        assertThat(seen).isEqualTo(expected);
    }
}
