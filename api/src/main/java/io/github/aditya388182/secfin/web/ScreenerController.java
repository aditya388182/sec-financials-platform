package io.github.aditya388182.secfin.web;

import io.github.aditya388182.secfin.service.MetricService;
import io.github.aditya388182.secfin.service.ScreenerService;
import io.github.aditya388182.secfin.web.dto.Dtos;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.math.BigDecimal;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1")
@Tag(name = "Screener and metrics")
public class ScreenerController {

    private final ScreenerService screener;
    private final MetricService metrics;

    public ScreenerController(ScreenerService screener, MetricService metrics) {
        this.screener = screener;
        this.metrics = metrics;
    }

    @GetMapping("/screener")
    @Operation(summary = "Filter companies by their latest annual value", description = "Keyset-paged on (value desc, cik).")
    public Dtos.ScreenerPage screener(
            @RequestParam(name = "metric") @Size(max = 40) String metric,
            @RequestParam(name = "min", required = false) BigDecimal min,
            @RequestParam(name = "max", required = false) BigDecimal max,
            @RequestParam(name = "sic2", required = false) @Pattern(regexp = "\\d{2}", message = "must be two digits") String sic2,
            @RequestParam(name = "limit", defaultValue = "20") @Min(1) @Max(50) int limit,
            @RequestParam(name = "cursor", required = false) @Size(max = 512) String cursor) {
        var p = screener.page(metric, min, max, sic2, limit, cursor);
        return new Dtos.ScreenerPage(p.metric().metric(), p.metric().label(), p.metric().unit(),
                p.items().stream().map(r -> new Dtos.ScreenerItem(r.cik(), r.ticker(), r.name(), Dtos.plain(r.value()),
                        r.fiscalLabel(), r.periodEnd(), r.derived(), r.sic2())).toList(), p.nextCursor());
    }

    @GetMapping("/metrics")
    @Operation(summary = "The 12 metric definitions")
    public List<Dtos.Metric> metrics() {
        return metrics.all().stream().map(m -> new Dtos.Metric(m.metric(), m.label(), m.unit(), m.periodType(),
                m.additive(), m.description())).toList();
    }
}
