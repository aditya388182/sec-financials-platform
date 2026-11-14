package io.github.aditya388182.secfin.web;

import io.github.aditya388182.secfin.service.CompanyService;
import io.github.aditya388182.secfin.web.dto.Dtos;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/companies")
@Tag(name = "Companies")
public class CompanyController {

    private final CompanyService companies;

    public CompanyController(CompanyService companies) {
        this.companies = companies;
    }

    @GetMapping
    @Operation(summary = "Prefix search on ticker and name", description = "Keyset-paged on (name, cik); pass next_cursor back as cursor.")
    public Dtos.CompanyPage search(
            @RequestParam(name = "q", required = false) @Size(max = 100) String q,
            @RequestParam(name = "limit", defaultValue = "20") @Min(1) @Max(50) int limit,
            @RequestParam(name = "cursor", required = false) @Size(max = 512) String cursor) {
        var page = companies.search(q, limit, cursor);
        return new Dtos.CompanyPage(page.items().stream().map(Dtos.CompanySummary::of).toList(), page.nextCursor());
    }

    @GetMapping("/{ticker}")
    @Operation(summary = "Company profile: names over time, SIC, fiscal year end, data coverage")
    public Dtos.CompanyProfile profile(@PathVariable("ticker") @Size(max = 20) String ticker) {
        var p = companies.profile(ticker);
        var c = p.company();
        List<Dtos.Name> history = p.names().stream()
                .map(n -> new Dtos.Name(n.name(), n.validFrom(), n.validTo(), n.current())).toList();
        List<Dtos.Name> former = history.stream().filter(n -> !n.current()).toList();
        var perMetric = p.coverage().stream().map(m -> new Dtos.MetricCoverage(m.metric(), m.quartersPresent(),
                m.quartersExpected(), m.coveragePct(), m.tagsUsed(), m.tagSwitched())).toList();
        return new Dtos.CompanyProfile(c.cik(), c.ticker(), c.name(), c.exchange(), c.sic(), c.sicDescription(),
                c.fiscalYearEnd(), former, history, new Dtos.CoverageSummary(c.coveragePct(), c.firstPeriodEnd(),
                        c.lastPeriodEnd(), c.lastFiled(), c.valuesCount(), perMetric));
    }
}
