package io.github.aditya388182.secfin.web;

import io.github.aditya388182.secfin.service.FinancialsService;
import io.github.aditya388182.secfin.web.dto.Dtos;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.time.LocalDate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1")
@Tag(name = "Financials")
public class FinancialsController {

    private static final String FREQ = "quarterly|annual";
    private final FinancialsService financials;

    public FinancialsController(FinancialsService financials) {
        this.financials = financials;
    }

    @GetMapping("/companies/{ticker}/financials")
    @Operation(summary = "Time series for 1-12 metrics",
            description = "as_of returns, per period, the latest version filed on or before that date (no look-ahead).")
    public Dtos.FinancialsResponse financials(
            @PathVariable("ticker") @Size(max = 20) String ticker,
            @Parameter(description = "comma-separated metric names; all 12 when omitted")
            @RequestParam(name = "metrics", required = false) @Size(max = 400) String metrics,
            @RequestParam(name = "freq", defaultValue = "quarterly") @Pattern(regexp = FREQ, message = "must be 'quarterly' or 'annual'") String freq,
            @RequestParam(name = "from", required = false) LocalDate from,
            @RequestParam(name = "to", required = false) LocalDate to,
            @RequestParam(name = "as_of", required = false) LocalDate asOf) {
        var s = financials.series(ticker, metrics, freq, from, to, asOf);
        int cik = s.company().cik();
        return new Dtos.FinancialsResponse(Dtos.CompanyRef.of(s.company()), s.freq(), s.asOf(),
                s.metrics().stream().map(m -> new Dtos.MetricSeries(m.metric().metric(), m.metric().label(),
                        m.metric().unit(), m.points().stream().map(p -> Dtos.Point.of(cik, p)).toList())).toList());
    }

    @GetMapping("/companies/{ticker}/financials/history")
    @Operation(summary = "Every reported version of one value (restatement view)")
    public Dtos.HistoryResponse history(
            @PathVariable("ticker") @Size(max = 20) String ticker,
            @RequestParam(name = "metric") @Size(max = 40) String metric,
            @RequestParam(name = "period_end") LocalDate periodEnd,
            @RequestParam(name = "freq", defaultValue = "quarterly") @Pattern(regexp = FREQ, message = "must be 'quarterly' or 'annual'") String freq) {
        var h = financials.history(ticker, metric, freq, periodEnd);
        int cik = h.company().cik();
        return new Dtos.HistoryResponse(Dtos.CompanyRef.of(h.company()), h.metric().metric(), h.metric().label(),
                h.metric().unit(), h.freq(), h.periodEnd(), h.versions().stream().map(v -> new Dtos.Version(v.filed(),
                        v.form(), v.accn(), Dtos.plain(v.value()), v.fiscalLabel(), v.reportedPeriodEnd(), v.tagUsed(),
                        v.derived(), v.derivation(), Dtos.filingUrl(cik, v.accn()))).toList());
    }

    @GetMapping("/compare")
    @Operation(summary = "One metric for 2-4 companies")
    public Dtos.CompareResponse compare(
            @RequestParam(name = "tickers") @Size(max = 100) String tickers,
            @RequestParam(name = "metric") @Size(max = 40) String metric,
            @RequestParam(name = "freq", defaultValue = "quarterly") @Pattern(regexp = FREQ, message = "must be 'quarterly' or 'annual'") String freq) {
        var c = financials.compare(tickers, metric, freq);
        return new Dtos.CompareResponse(c.metric().metric(), c.metric().label(), c.metric().unit(), c.freq(),
                c.companies().stream().map(s -> new Dtos.CompareSeries(Dtos.CompanyRef.of(s.company()),
                        s.metrics().getFirst().points().stream().map(p -> new Dtos.ComparePoint(p.periodEnd(),
                                p.fiscalLabel(), Dtos.plain(p.value()), p.derived())).toList())).toList());
    }
}
