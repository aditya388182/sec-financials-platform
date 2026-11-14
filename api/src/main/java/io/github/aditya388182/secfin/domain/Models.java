package io.github.aditya388182.secfin.domain;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.util.Map;

/** Read models returned by repositories (plain records; never exposed directly in responses). */
public final class Models {

    private Models() {}

    public record CompanyRow(int cik, String ticker, String name, String exchange, String sic, String sicDescription,
            String sic2, String fiscalYearEnd, LocalDate firstPeriodEnd, LocalDate lastPeriodEnd, LocalDate lastFiled,
            int valuesCount, BigDecimal coveragePct) {}

    public record NameRow(String name, LocalDate validFrom, LocalDate validTo, boolean current, String source) {}

    public record MetricRow(String metric, String label, String unit, String periodType, boolean additive,
            String description, int sortOrder) {}

    public record ValueRow(String metric, String periodType, int fiscalYear, Integer fiscalQuarter, String fiscalLabel,
            LocalDate periodStart, LocalDate periodEnd, BigDecimal value, String accn, String form, LocalDate filed,
            String tagUsed, boolean derived, String derivation, boolean restated, BigDecimal firstReportedValue,
            int versionCount) {}

    public record VersionRow(LocalDate periodEnd, LocalDate reportedPeriodEnd, String fiscalLabel, BigDecimal value,
            String accn, String form, LocalDate filed, String tagUsed, boolean derived, String derivation) {}

    public record ScreenerRow(int cik, String ticker, String name, String metric, BigDecimal value, String fiscalLabel,
            LocalDate periodEnd, boolean derived, String sic2) {}

    public record CoverageRow(String metric, long companies, long present, long expected, long derivedQuarters,
            long tagSwitches) {}

    public record CompanyCoverageRow(String metric, int quartersPresent, int quartersExpected, BigDecimal coveragePct,
            String tagsUsed, boolean tagSwitched) {}

    public record RunRow(String runId, LocalDate logicalDate, String mode, String status, Instant startedAt,
            Instant finishedAt, Map<String, Object> taskTimings, Integer changedCiks, Integer requests,
            Integer retries, Integer http429, Map<String, Object> rowCounts, Long publishId, String error) {}

    public record PublishRow(long publishId, String runId, Instant publishedAt, Map<String, Object> rowCounts,
            Map<String, Object> dbtSummary, Map<String, Object> coverageSummary, String warehouseTarget,
            String gitCommit) {}
}
