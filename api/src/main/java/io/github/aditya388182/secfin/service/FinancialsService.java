package io.github.aditya388182.secfin.service;

import io.github.aditya388182.secfin.domain.ApiException;
import io.github.aditya388182.secfin.domain.Models.CompanyRow;
import io.github.aditya388182.secfin.domain.Models.MetricRow;
import io.github.aditya388182.secfin.domain.Models.ValueRow;
import io.github.aditya388182.secfin.domain.Models.VersionRow;
import io.github.aditya388182.secfin.repository.FinancialsRepository;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.stereotype.Service;

/** Time series, point-in-time (as_of) series, version history and comparisons. */
@Service
public class FinancialsService {

    public record MetricSeries(MetricRow metric, List<ValueRow> points) {}

    public record Series(CompanyRow company, String freq, LocalDate asOf, List<MetricSeries> metrics) {}

    public record History(CompanyRow company, MetricRow metric, String freq, LocalDate periodEnd,
            List<VersionRow> versions) {}

    public record Comparison(MetricRow metric, String freq, List<Series> companies) {}

    private final FinancialsRepository repository;
    private final CompanyService companies;
    private final MetricService metrics;

    public FinancialsService(FinancialsRepository repository, CompanyService companies, MetricService metrics) {
        this.repository = repository;
        this.companies = companies;
        this.metrics = metrics;
    }

    public static String periodType(String freq) {
        if (freq == null || freq.isBlank() || freq.equals("quarterly")) {
            return "quarter";
        }
        if (freq.equals("annual")) {
            return "annual";
        }
        throw ApiException.invalidField("freq", "must be 'quarterly' or 'annual'");
    }

    @Cacheable(cacheNames = "financials",
            key = "@dataVersion.current() + '|' + #ticker.toLowerCase() + '|' + #metricsCsv + '|' + #freq + '|' + #from + '|' + #to + '|' + #asOf")
    public Series series(String ticker, String metricsCsv, String freq, LocalDate from, LocalDate to, LocalDate asOf) {
        String pt = periodType(freq);
        if (from != null && to != null && from.isAfter(to)) {
            throw ApiException.invalidField("from", "must not be after 'to'");
        }
        List<MetricRow> wanted = metrics.parseList("metrics", metricsCsv);
        CompanyRow company = companies.resolve(ticker);
        List<String> names = wanted.stream().map(MetricRow::metric).toList();
        List<ValueRow> rows = asOf == null
                ? repository.latest(company.cik(), pt, names, from, to)
                : repository.asOf(company.cik(), pt, names, from, to, asOf);
        Map<String, List<ValueRow>> byMetric = rows.stream()
                .collect(Collectors.groupingBy(ValueRow::metric, Collectors.toList()));
        List<MetricSeries> out = new ArrayList<>();
        for (MetricRow m : wanted) {
            out.add(new MetricSeries(m, byMetric.getOrDefault(m.metric(), List.of())));
        }
        return new Series(company, pt.equals("quarter") ? "quarterly" : "annual", asOf, out);
    }

    @Cacheable(cacheNames = "history",
            key = "@dataVersion.current() + '|' + #ticker.toLowerCase() + '|' + #metric + '|' + #freq + '|' + #periodEnd")
    public History history(String ticker, String metric, String freq, LocalDate periodEnd) {
        String pt = periodType(freq);
        MetricRow m = metrics.require("metric", metric);
        CompanyRow company = companies.resolve(ticker);
        List<VersionRow> versions = repository.history(company.cik(), pt, m.metric(), periodEnd);
        if (versions.isEmpty()) {
            throw ApiException.notFound("VALUE_NOT_FOUND",
                    "No " + metric + " value for " + company.ticker() + " with period_end " + periodEnd);
        }
        return new History(company, m, pt.equals("quarter") ? "quarterly" : "annual", periodEnd, versions);
    }

    @Cacheable(cacheNames = "compare",
            key = "@dataVersion.current() + '|' + #tickersCsv.toLowerCase() + '|' + #metric + '|' + #freq")
    public Comparison compare(String tickersCsv, String metric, String freq) {
        List<String> tickers = new ArrayList<>(new LinkedHashSet<>(List.of(tickersCsv.split(",")).stream()
                .map(String::trim).filter(s -> !s.isEmpty()).map(String::toUpperCase).toList()));
        if (tickers.size() < 2 || tickers.size() > 4) {
            throw ApiException.invalidField("tickers", "between 2 and 4 distinct tickers");
        }
        MetricRow m = metrics.require("metric", metric);
        List<Series> out = new ArrayList<>();
        for (String t : tickers) {
            out.add(series(t, m.metric(), freq, null, null, null));
        }
        return new Comparison(m, periodType(freq).equals("quarter") ? "quarterly" : "annual", out);
    }
}
