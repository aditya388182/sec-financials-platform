package io.github.aditya388182.secfin.integration;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.startsWith;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.jayway.jsonpath.JsonPath;
import io.github.aditya388182.secfin.service.DataVersionService;
import java.sql.Connection;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import javax.sql.DataSource;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.core.io.ClassPathResource;
import org.springframework.http.MediaType;
import org.springframework.jdbc.datasource.init.ScriptUtils;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

/**
 * Every endpoint against real Postgres: Flyway creates the schema, then the serving data produced by the real
 * publisher from the 5-company fixture (scripts/make_api_fixture.sh) is loaded.
 */
@SpringBootTest
@AutoConfigureMockMvc
@Testcontainers
@TestPropertySource(properties = {"secfin.rate-limit.anonymous-per-minute=100000", "secfin.cursor-secret=it-secret"})
class ApiIntegrationTest {

    /** postgres:18.6-alpine3.24, pinned by digest (Testcontainers does not accept tag and digest together). */
    static final String IMAGE =
            "postgres@sha256:9ba53c7d41ea093baf5c1ba635ba5434c4f979880527d49bb7d9237d3193085b";

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer(
            DockerImageName.parse(IMAGE).asCompatibleSubstituteFor("postgres"));

    private static boolean loaded;

    @Autowired MockMvc mvc;
    @Autowired DataSource dataSource;
    @Autowired DataVersionService version;

    @BeforeEach
    void loadFixture() throws Exception {
        if (!loaded) {
            try (Connection c = dataSource.getConnection()) {
                ScriptUtils.executeSqlScript(c, new ClassPathResource("db/serving_fixture.sql"));
            }
            loaded = true;
        }
        version.refresh();
    }

    @Test
    void searchFindsByTickerAndNamePrefix() throws Exception {
        mvc.perform(get("/api/v1/companies").param("q", "aa"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items[0].ticker").value("AAPL"));
        mvc.perform(get("/api/v1/companies").param("q", "meta"))
                .andExpect(jsonPath("$.items[0].cik").value(1326801));
        mvc.perform(get("/api/v1/companies").param("q", "%"))
                .andExpect(jsonPath("$.items", hasSize(0)));  // LIKE wildcards are escaped
    }

    @Test
    void keysetPagingVisitsEveryCompanyOnceAndTamperedCursorIs400() throws Exception {
        List<Integer> seen = new ArrayList<>();
        String cursor = null;
        String last = null;
        do {
            var req = get("/api/v1/companies").param("limit", "2");
            if (cursor != null) {
                req = req.param("cursor", cursor);
            }
            String body = mvc.perform(req).andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
            seen.addAll(JsonPath.read(body, "$.items[*].cik"));
            last = cursor;
            cursor = JsonPath.read(body, "$.next_cursor");
        } while (cursor != null);
        assertThat(seen).hasSize(5).doesNotHaveDuplicates();
        String tampered = last.substring(0, last.length() - 2) + (last.endsWith("AA") ? "BB" : "AA");
        mvc.perform(get("/api/v1/companies").param("cursor", tampered))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.errors[0].field").value("cursor"));
    }

    @Test
    void profileHasFormerNamesAndCoverage() throws Exception {
        mvc.perform(get("/api/v1/companies/meta"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.name").value("Meta Platforms, Inc."))
                .andExpect(jsonPath("$.fiscal_year_end").value("1231"))
                .andExpect(jsonPath("$.former_names[0].name").value("Facebook Inc"))
                .andExpect(jsonPath("$.former_names[0].valid_from").value("2005-05-06"))
                .andExpect(jsonPath("$.former_names[0].valid_to").value("2021-10-27"))
                .andExpect(jsonPath("$.coverage.per_metric", hasSize(12)));
        mvc.perform(get("/api/v1/companies/1326801")).andExpect(jsonPath("$.ticker").value("META"));
        mvc.perform(get("/api/v1/companies/ZZZZ"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("COMPANY_NOT_FOUND"));
    }

    @Test
    void financialsCarryFiscalLabelsDerivedFlagsAndFilingLinks() throws Exception {
        String body = mvc.perform(get("/api/v1/companies/AAPL/financials").param("metrics", "revenue")
                        .param("from", "2025-10-01").param("to", "2026-09-30"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.freq").value("quarterly"))
                .andExpect(jsonPath("$.metrics[0].metric").value("revenue"))
                .andReturn().getResponse().getContentAsString();
        List<String> labels = JsonPath.read(body, "$.metrics[0].points[*].fiscal_label");
        assertThat(labels).containsExactly("FY2026 Q1", "FY2026 Q2", "FY2026 Q3", "FY2026 Q4");
        assertThat(JsonPath.<Object>read(body, "$.metrics[0].points[0].value").toString()).isEqualTo("143756000000");
        assertThat(JsonPath.<Boolean>read(body, "$.metrics[0].points[3].derived")).isTrue();
        assertThat(JsonPath.<String>read(body, "$.metrics[0].points[3].derivation")).isEqualTo("q4_from_fy");
        assertThat(JsonPath.<String>read(body, "$.metrics[0].points[0].filing_url"))
                .startsWith("https://www.sec.gov/Archives/edgar/data/320193/");
        mvc.perform(get("/api/v1/companies/AAPL/financials").param("metrics", "revenue,bogus"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.errors[0].field").value("metrics"));
    }

    @Test
    void asOfReturnsWhatWasKnownThen() throws Exception {
        String path = "/api/v1/companies/TSN/financials";
        // FY2020 (ended 2020-10-03): 10-K 2020-11-16 said 2,140 M; the 10-K/A of 2021-02-11 restated it to 2,061 M
        mvc.perform(get(path).param("metrics", "net_income").param("freq", "annual").param("from", "2020-10-03")
                        .param("to", "2020-10-03").param("as_of", "2020-12-01"))
                .andExpect(jsonPath("$.as_of").value("2020-12-01"))
                .andExpect(jsonPath("$.metrics[0].points[0].value").value(2140000000))
                .andExpect(jsonPath("$.metrics[0].points[0].restated").value(false))
                .andExpect(jsonPath("$.metrics[0].points[0].form").value("10-K"));
        mvc.perform(get(path).param("metrics", "net_income").param("freq", "annual").param("from", "2020-10-03")
                        .param("to", "2020-10-03").param("as_of", "2021-03-01"))
                .andExpect(jsonPath("$.metrics[0].points[0].value").value(2061000000))
                .andExpect(jsonPath("$.metrics[0].points[0].restated").value(true))
                .andExpect(jsonPath("$.metrics[0].points[0].form").value("10-K/A"));
        mvc.perform(get(path).param("metrics", "net_income").param("freq", "annual").param("from", "2020-10-03")
                        .param("to", "2020-10-03"))
                .andExpect(jsonPath("$.metrics[0].points[0].value").value(2061000000))
                .andExpect(jsonPath("$.metrics[0].points[0].first_reported_value").value(2140000000));
        mvc.perform(get(path).param("metrics", "net_income").param("freq", "annual").param("from", "2020-10-03")
                        .param("to", "2020-10-03").param("as_of", "2020-11-01"))
                .andExpect(jsonPath("$.metrics[0].points", hasSize(0)));  // not filed yet: no look-ahead
    }

    @Test
    void historyListsEveryVersion() throws Exception {
        mvc.perform(get("/api/v1/companies/TSN/financials/history").param("metric", "net_income")
                        .param("period_end", "2020-10-03").param("freq", "annual"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.versions[0].value").value(2140000000))
                .andExpect(jsonPath("$.versions[*].form", hasItem("10-K/A")));
        mvc.perform(get("/api/v1/companies/TSN/financials/history").param("metric", "net_income")
                        .param("period_end", "1999-01-01").param("freq", "annual"))
                .andExpect(status().isNotFound()).andExpect(jsonPath("$.code").value("VALUE_NOT_FOUND"));
    }

    @Test
    void compareTwoToFourCompanies() throws Exception {
        mvc.perform(get("/api/v1/compare").param("tickers", "AAPL,MSFT").param("metric", "revenue").param("freq", "annual"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.series", hasSize(2)))
                .andExpect(jsonPath("$.series[1].company.ticker").value("MSFT"));
        mvc.perform(get("/api/v1/compare").param("tickers", "AAPL,MSFT,WMT,META,TSN").param("metric", "revenue"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.errors[0].field").value("tickers"));
        mvc.perform(get("/api/v1/compare").param("tickers", "AAPL,NOPE").param("metric", "revenue"))
                .andExpect(status().isNotFound());
    }

    @Test
    void screenerPagesByValueDescending() throws Exception {
        String first = mvc.perform(get("/api/v1/screener").param("metric", "revenue").param("limit", "3"))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        List<Integer> page1 = JsonPath.read(first, "$.items[*].cik");
        String cursor = JsonPath.read(first, "$.next_cursor");
        String second = mvc.perform(get("/api/v1/screener").param("metric", "revenue").param("limit", "3")
                .param("cursor", cursor)).andReturn().getResponse().getContentAsString();
        List<Integer> page2 = JsonPath.read(second, "$.items[*].cik");
        assertThat(page1).hasSize(3);
        assertThat(page2).hasSize(2);
        var all = new HashSet<>(page1);
        all.addAll(page2);
        assertThat(all).hasSize(5);
        mvc.perform(get("/api/v1/screener").param("metric", "revenue").param("min", "300000000000"))
                .andExpect(jsonPath("$.items[*].ticker", hasItem("WMT")));
        mvc.perform(get("/api/v1/screener").param("metric", "nope")).andExpect(status().isBadRequest());
    }

    @Test
    void metricsStatusCoverageAndDocs() throws Exception {
        mvc.perform(get("/api/v1/metrics")).andExpect(jsonPath("$", hasSize(12)))
                .andExpect(jsonPath("$[0].metric").value("revenue"));
        mvc.perform(get("/api/v1/pipeline/status")).andExpect(status().isOk())
                .andExpect(jsonPath("$.data_version").value(1))
                .andExpect(header().doesNotExist("ETag"));
        mvc.perform(get("/api/v1/coverage")).andExpect(status().isOk())
                .andExpect(jsonPath("$.per_metric", hasSize(12)));
        mvc.perform(get("/api/v1/openapi.json")).andExpect(status().isOk())
                .andExpect(jsonPath("$.paths['/api/v1/companies/{ticker}/financials']").exists());
        mvc.perform(get("/actuator/health/readiness")).andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("UP"));
        mvc.perform(get("/actuator/health/liveness")).andExpect(status().isOk());
    }

    @Test
    void etagEndToEnd() throws Exception {
        String etag = mvc.perform(get("/api/v1/companies/AAPL")).andExpect(status().isOk())
                .andExpect(header().string("X-Data-Version", "1"))
                .andReturn().getResponse().getHeader("ETag");
        assertThat(etag).startsWith("\"1-");
        mvc.perform(get("/api/v1/companies/AAPL").header("If-None-Match", etag)).andExpect(status().isNotModified());
    }

    @Test
    void apiKeysAreShownOnceLimitedPerIpAndRaiseTheRateLimit() throws Exception {
        String ip = "203.0.113.77";
        String key = null;
        for (int i = 0; i < 3; i++) {
            String body = mvc.perform(post("/api/v1/keys").with(r -> { r.setRemoteAddr(ip); return r; })
                            .contentType(MediaType.APPLICATION_JSON).content("{\"label\":\"it " + i + "\"}"))
                    .andExpect(status().isCreated())
                    .andExpect(jsonPath("$.key", startsWith("sfk_")))
                    .andExpect(jsonPath("$.requests_per_minute").value(600))
                    .andReturn().getResponse().getContentAsString();
            key = JsonPath.read(body, "$.key");
        }
        mvc.perform(post("/api/v1/keys").with(r -> { r.setRemoteAddr(ip); return r; })
                        .contentType(MediaType.APPLICATION_JSON).content("{\"label\":\"one too many\"}"))
                .andExpect(status().isTooManyRequests())
                .andExpect(header().exists("Retry-After"))
                .andExpect(jsonPath("$.code").value("KEY_LIMIT"));
        mvc.perform(post("/api/v1/keys").contentType(MediaType.APPLICATION_JSON).content("{\"label\":\"\"}"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.errors[0].field").value("label"));
        mvc.perform(get("/api/v1/metrics").header("X-API-Key", key))
                .andExpect(status().isOk()).andExpect(header().string("X-RateLimit-Limit", "600"));
        try (Connection c = dataSource.getConnection(); var st = c.createStatement();
             var rs = st.executeQuery("select count(*) from app.api_keys where key_sha256 like '%" + "sfk_" + "%'")) {
            rs.next();
            assertThat(rs.getInt(1)).isZero(); // only hashes are stored
        }
        mvc.perform(get("/api/v1/metrics").header("X-API-Key", "sfk_not-a-real-key"))
                .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.detail", containsString("X-API-Key")));
    }
}
