package io.github.aditya388182.secfin.web;

import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.notNullValue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import io.github.aditya388182.secfin.domain.ApiException;
import io.github.aditya388182.secfin.ratelimit.ClientIpResolver;
import io.github.aditya388182.secfin.service.ApiKeyService;
import io.github.aditya388182.secfin.service.CompanyService;
import io.github.aditya388182.secfin.service.DataVersionService;
import io.github.aditya388182.secfin.service.FinancialsService;
import io.github.aditya388182.secfin.service.MetricService;
import io.github.aditya388182.secfin.service.PipelineService;
import io.github.aditya388182.secfin.service.ScreenerService;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

/** Web slice: validation, Problem Details shape, ETag 304 without touching services, rate-limit headers and 429. */
@WebMvcTest
@Import(ClientIpResolver.class)
@TestPropertySource(properties = {"secfin.rate-limit.anonymous-per-minute=5", "secfin.cursor-secret=test"})
class WebSliceTest {

    private static final AtomicInteger IP = new AtomicInteger(1);

    @Autowired MockMvc mvc;
    @MockitoBean CompanyService companies;
    @MockitoBean FinancialsService financials;
    @MockitoBean ScreenerService screener;
    @MockitoBean MetricService metrics;
    @MockitoBean PipelineService pipeline;
    @MockitoBean ApiKeyService keys;
    @MockitoBean DataVersionService version;

    private String ip;

    @BeforeEach
    void setUp() {
        ip = "198.51.100." + IP.getAndIncrement(); // a fresh client IP per test: its own rate-limit bucket
        when(version.current()).thenReturn(7L);
        when(companies.search(any(), anyInt(), any())).thenReturn(new CompanyService.Page(List.of(), null));
    }

    private MockHttpServletRequestBuilder from(MockHttpServletRequestBuilder b) {
        return b.with(r -> {
            r.setRemoteAddr(ip);
            return r;
        });
    }

    @Test
    void invalidParameterGivesProblemDetailsListingTheField() throws Exception {
        mvc.perform(from(get("/api/v1/companies").param("limit", "0")))
                .andExpect(status().isBadRequest())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.status").value(400))
                .andExpect(jsonPath("$.code").value("VALIDATION_FAILED"))
                .andExpect(jsonPath("$.type", containsString("#validation-failed")))
                .andExpect(jsonPath("$.instance").value("/api/v1/companies"))
                .andExpect(jsonPath("$.errors[0].field").value("limit"));
    }

    @Test
    void everyBadFieldIsListed() throws Exception {
        mvc.perform(from(get("/api/v1/screener").param("metric", "revenue").param("limit", "99").param("sic2", "abc")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.errors", hasSize(2)));
    }

    @Test
    void typeMismatchNamesTheParameter() throws Exception {
        mvc.perform(from(get("/api/v1/companies/AAPL/financials").param("as_of", "yesterday")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.errors[0].field").value("as_of"))
                .andExpect(jsonPath("$.errors[0].message", containsString("YYYY-MM-DD")));
    }

    @Test
    void serviceErrorsAndUnknownRoutesAreProblems() throws Exception {
        when(companies.profile("NOPE")).thenThrow(ApiException.notFound("COMPANY_NOT_FOUND", "No company NOPE"));
        mvc.perform(from(get("/api/v1/companies/NOPE")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("COMPANY_NOT_FOUND"))
                .andExpect(jsonPath("$.title").value("Not found"))
                .andExpect(jsonPath("$.request_id", notNullValue()));
        mvc.perform(from(get("/api/v1/nothing-here")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("NOT_FOUND"));
    }

    @Test
    @org.junit.jupiter.api.extension.ExtendWith(org.springframework.boot.test.system.OutputCaptureExtension.class)
    void unexpectedErrorsNeverLeakAStackTrace(org.springframework.boot.test.system.CapturedOutput output) throws Exception {
        when(metrics.all()).thenThrow(new IllegalStateException("db password is hunter2"));
        mvc.perform(from(get("/api/v1/metrics")))
                .andExpect(status().isInternalServerError())
                .andExpect(jsonPath("$.code").value("INTERNAL_ERROR"))
                .andExpect(content().string(not(containsString("hunter2"))))
                .andExpect(content().string(not(containsString("IllegalStateException"))))
                .andExpect(content().string(not(containsString("at io.github"))));
        org.assertj.core.api.Assertions.assertThat(output.getAll())
                .contains("java.lang.IllegalStateException").doesNotContain("hunter2"); // nor in the server log
    }

    @Test
    void etagMatchAnswers304WithoutCallingTheService() throws Exception {
        var first = mvc.perform(from(get("/api/v1/companies").param("q", "ap").param("limit", "5")))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Data-Version", "7"))
                .andExpect(header().string("Cache-Control", "public, max-age=60"))
                .andReturn();
        String etag = first.getResponse().getHeader("ETag");
        org.assertj.core.api.Assertions.assertThat(etag).startsWith("\"7-").hasSize(20);
        // same query, parameters in another order: same ETag -> 304, and the service is not called again
        mvc.perform(from(get("/api/v1/companies").param("limit", "5").param("q", "ap")).header("If-None-Match", etag))
                .andExpect(status().isNotModified())
                .andExpect(header().string("ETag", etag));
        verify(companies, times(1)).search(any(), anyInt(), any());
        // a publish changes the version: the old ETag no longer matches
        when(version.current()).thenReturn(8L);
        mvc.perform(from(get("/api/v1/companies").param("q", "ap").param("limit", "5")).header("If-None-Match", etag))
                .andExpect(status().isOk())
                .andExpect(header().string("ETag", containsString("\"8-")));
    }

    @Test
    void rateLimitHeadersThen429WithRetryAfter() throws Exception {
        for (int i = 0; i < 5; i++) {
            mvc.perform(from(get("/api/v1/companies")))
                    .andExpect(status().isOk())
                    .andExpect(header().string("X-RateLimit-Limit", "5"))
                    .andExpect(header().string("X-RateLimit-Remaining", Integer.toString(4 - i)));
        }
        mvc.perform(from(get("/api/v1/companies")))
                .andExpect(status().isTooManyRequests())
                .andExpect(header().exists("Retry-After"))
                .andExpect(jsonPath("$.code").value("RATE_LIMITED"))
                .andExpect(jsonPath("$.retry_after_seconds", notNullValue()));
    }

    @Test
    void forwardedForFromAnUntrustedPeerDoesNotEscapeTheLimit() throws Exception {
        for (int i = 0; i < 5; i++) {
            mvc.perform(from(get("/api/v1/companies")).header("X-Forwarded-For", "203.0.113." + i))
                    .andExpect(status().isOk());
        }
        mvc.perform(from(get("/api/v1/companies")).header("X-Forwarded-For", "203.0.113.99"))
                .andExpect(status().isTooManyRequests());
    }

    @Test
    void invalidApiKeyIs401AndValidKeyGetsTheKeyLimit() throws Exception {
        when(keys.authenticate("sfk_bad")).thenReturn(Optional.empty());
        when(keys.authenticate("sfk_good")).thenReturn(Optional.of(new ApiKeyService.Principal(42, "sfk_good")));
        mvc.perform(from(get("/api/v1/companies")).header("X-API-Key", "sfk_bad"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("INVALID_API_KEY"));
        mvc.perform(from(get("/api/v1/companies")).header("X-API-Key", "sfk_good"))
                .andExpect(status().isOk())
                .andExpect(header().string("X-RateLimit-Limit", "600"));
    }

    @Test
    void requestIdIsEchoedWhenSafeAndGeneratedOtherwise() throws Exception {
        mvc.perform(from(get("/api/v1/companies")).header("X-Request-Id", "abc-123"))
                .andExpect(header().string("X-Request-Id", "abc-123"));
        mvc.perform(from(get("/api/v1/companies")).header("X-Request-Id", "bad id <script>"))
                .andExpect(header().string("X-Request-Id", not("bad id <script>")));
    }
}
