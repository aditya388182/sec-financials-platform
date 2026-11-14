package io.github.aditya388182.secfin.web.dto;

import io.github.aditya388182.secfin.domain.Models;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/** Response and request records (JSON in snake_case). Domain rows are mapped here, never serialized directly. */
public final class Dtos {

    private Dtos() {}

    /** Exact decimals without trailing zeros or exponent notation (391035000000, 8.19). */
    public static BigDecimal plain(BigDecimal v) {
        if (v == null) {
            return null;
        }
        BigDecimal s = v.stripTrailingZeros();
        return s.scale() < 0 ? s.setScale(0) : s;
    }

    public static String filingUrl(int cik, String accn) {
        return "https://www.sec.gov/Archives/edgar/data/" + cik + "/" + accn.replace("-", "") + "/";
    }

    public record CompanySummary(int cik, String ticker, String name, String exchange, String sicDescription) {
        public static CompanySummary of(Models.CompanyRow r) {
            return new CompanySummary(r.cik(), r.ticker(), r.name(), r.exchange(), r.sicDescription());
        }
    }

    public record CompanyPage(List<CompanySummary> items, String nextCursor) {}

    public record CompanyRef(int cik, String ticker, String name) {
        public static CompanyRef of(Models.CompanyRow r) {
            return new CompanyRef(r.cik(), r.ticker(), r.name());
        }
    }

    public record Name(String name, LocalDate validFrom, LocalDate validTo, boolean current) {}

    public record MetricCoverage(String metric, int quartersPresent, int quartersExpected, BigDecimal coveragePct,
            String tagsUsed, boolean tagSwitched) {}

    public record CoverageSummary(BigDecimal coveragePct, LocalDate firstPeriodEnd, LocalDate lastPeriodEnd,
            LocalDate lastFiled, int valuesCount, List<MetricCoverage> perMetric) {}

    public record CompanyProfile(int cik, String ticker, String name, String exchange, String sic,
            String sicDescription, String fiscalYearEnd, List<Name> formerNames, List<Name> nameHistory,
            CoverageSummary coverage) {}

    public record Point(LocalDate periodEnd, LocalDate periodStart, String fiscalLabel, int fiscalYear,
            Integer fiscalQuarter, BigDecimal value, boolean derived, String derivation, boolean restated,
            BigDecimal firstReportedValue, int versionCount, String tagUsed, String accn, String form,
            LocalDate filed, String filingUrl) {
        public static Point of(int cik, Models.ValueRow r) {
            return new Point(r.periodEnd(), r.periodStart(), r.fiscalLabel(), r.fiscalYear(), r.fiscalQuarter(),
                    plain(r.value()), r.derived(), r.derivation(), r.restated(), plain(r.firstReportedValue()),
                    r.versionCount(), r.tagUsed(), r.accn(), r.form(), r.filed(), Dtos.filingUrl(cik, r.accn()));
        }
    }

    public record MetricSeries(String metric, String label, String unit, List<Point> points) {}

    public record FinancialsResponse(CompanyRef company, String freq, LocalDate asOf, List<MetricSeries> metrics) {}

    public record Version(LocalDate filed, String form, String accn, BigDecimal value, String fiscalLabel,
            LocalDate reportedPeriodEnd, String tagUsed, boolean derived, String derivation, String filingUrl) {}

    public record HistoryResponse(CompanyRef company, String metric, String label, String unit, String freq,
            LocalDate periodEnd, List<Version> versions) {}

    public record ComparePoint(LocalDate periodEnd, String fiscalLabel, BigDecimal value, boolean derived) {}

    public record CompareSeries(CompanyRef company, List<ComparePoint> points) {}

    public record CompareResponse(String metric, String label, String unit, String freq, List<CompareSeries> series) {}

    public record ScreenerItem(int cik, String ticker, String name, BigDecimal value, String fiscalLabel,
            LocalDate periodEnd, boolean derived, String sic2) {}

    public record ScreenerPage(String metric, String label, String unit, List<ScreenerItem> items, String nextCursor) {}

    public record Metric(String metric, String label, String unit, String periodType, boolean additive,
            String description) {}

    public record Run(String runId, LocalDate logicalDate, String mode, String status, Instant startedAt,
            Instant finishedAt, Long durationSeconds, Integer changedCiks, Integer requests, Integer retries,
            Integer http429, Map<String, Object> rows, Map<String, Object> taskTimings, String error) {}

    public record DbtTests(Map<String, Object> tests, Map<String, Object> unitTests, Object models) {}

    public record Freshness(Instant lastSuccessAt, Long hoursSinceLastSuccess, LocalDate newestPeriodEnd) {}

    public record PipelineStatus(long dataVersion, Instant publishedAt, String publishRunId, String warehouseTarget,
            String gitCommit, Map<String, Object> rowCounts, DbtTests dbt, Freshness freshness, List<Run> runs) {}

    public record CoverageMetric(String metric, long companies, long quartersPresent, long quartersExpected,
            BigDecimal coveragePct, long derivedQuarters, long tagSwitches) {}

    public record CoverageResponse(long dataVersion, Object window, BigDecimal universeCoveragePct,
            List<CoverageMetric> perMetric, Object dataQuality, Object assetsIdentity) {}

    public record KeyRequest(@NotBlank @Size(max = 60) String label) {}

    public record KeyResponse(String key, String keyPrefix, String label, Instant createdAt, int requestsPerMinute,
            String note) {}
}
