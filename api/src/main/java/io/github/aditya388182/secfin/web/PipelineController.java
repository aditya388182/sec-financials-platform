package io.github.aditya388182.secfin.web;

import io.github.aditya388182.secfin.domain.Models.RunRow;
import io.github.aditya388182.secfin.service.PipelineService;
import io.github.aditya388182.secfin.web.dto.Dtos;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.LocalDate;
import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1")
@Tag(name = "Pipeline")
public class PipelineController {

    private final PipelineService pipeline;

    public PipelineController(PipelineService pipeline) {
        this.pipeline = pipeline;
    }

    @GetMapping("/pipeline/status")
    @Operation(summary = "Last runs, dbt test results, freshness and the current data version")
    public Dtos.PipelineStatus status() {
        var s = pipeline.status();
        var pub = s.publish().orElse(null);
        Map<String, Object> dbt = pub == null ? null : pub.dbtSummary();
        Map<String, Object> cov = pub == null ? null : pub.coverageSummary();
        LocalDate newest = null;
        if (cov != null && cov.get("window") instanceof Map<?, ?> w && w.get("to") != null) {
            newest = null; // window end is a calendar quarter label, not a date; freshness uses run times
        }
        return new Dtos.PipelineStatus(s.dataVersion(), pub == null ? null : pub.publishedAt(),
                pub == null ? null : pub.runId(), pub == null ? null : pub.warehouseTarget(),
                pub == null ? null : pub.gitCommit(), pub == null ? null : pub.rowCounts(),
                dbt == null ? null : new Dtos.DbtTests(asMap(dbt.get("tests")), asMap(dbt.get("unit_tests")),
                        dbt.get("models_total")),
                new Dtos.Freshness(s.lastSuccess().map(RunRow::finishedAt).orElse(null), s.hoursSinceLastSuccess(),
                        newest),
                s.runs().stream().map(PipelineController::run).toList());
    }

    @GetMapping("/coverage")
    @Operation(summary = "Coverage of the last 12 calendar quarters, overall and per metric")
    public Dtos.CoverageResponse coverage() {
        var c = pipeline.coverage();
        Map<String, Object> summary = c.publish().map(p -> p.coverageSummary()).orElse(null);
        long present = c.perMetric().stream().mapToLong(m -> m.present()).sum();
        long expected = c.perMetric().stream().mapToLong(m -> m.expected()).sum();
        return new Dtos.CoverageResponse(c.dataVersion(), summary == null ? null : summary.get("window"),
                pct(present, expected),
                c.perMetric().stream().map(m -> new Dtos.CoverageMetric(m.metric(), m.companies(), m.present(),
                        m.expected(), pct(m.present(), m.expected()), m.derivedQuarters(), m.tagSwitches())).toList(),
                summary == null ? null : summary.get("data_quality"),
                summary == null ? null : summary.get("assets_identity"));
    }

    private static Dtos.Run run(RunRow r) {
        Long seconds = r.finishedAt() == null ? null : Duration.between(r.startedAt(), r.finishedAt()).toSeconds();
        return new Dtos.Run(r.runId(), r.logicalDate(), r.mode(), r.status(), r.startedAt(), r.finishedAt(), seconds,
                r.changedCiks(), r.requests(), r.retries(), r.http429(), r.rowCounts(), r.taskTimings(), r.error());
    }

    private static BigDecimal pct(long num, long den) {
        return den == 0 ? null : BigDecimal.valueOf(num * 100L).divide(BigDecimal.valueOf(den), 2, RoundingMode.HALF_EVEN);
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> asMap(Object o) {
        return o instanceof Map<?, ?> m ? (Map<String, Object>) m : null;
    }
}
