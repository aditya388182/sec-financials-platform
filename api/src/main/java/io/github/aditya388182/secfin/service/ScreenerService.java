package io.github.aditya388182.secfin.service;

import io.github.aditya388182.secfin.domain.ApiException;
import io.github.aditya388182.secfin.domain.Models.MetricRow;
import io.github.aditya388182.secfin.domain.Models.ScreenerRow;
import io.github.aditya388182.secfin.repository.ScreenerRepository;
import java.math.BigDecimal;
import java.util.List;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.stereotype.Service;

/** Latest annual value per company, filtered by metric, min/max and 2-digit SIC; keyset on (value desc, cik). */
@Service
public class ScreenerService {

    public record Page(MetricRow metric, List<ScreenerRow> items, String nextCursor) {}

    private final ScreenerRepository repository;
    private final MetricService metrics;
    private final CursorCodec cursors;

    public ScreenerService(ScreenerRepository repository, MetricService metrics, CursorCodec cursors) {
        this.repository = repository;
        this.metrics = metrics;
        this.cursors = cursors;
    }

    @Cacheable(cacheNames = "screener",
            key = "@dataVersion.current() + '|' + #metric + '|' + #min + '|' + #max + '|' + #sic2 + '|' + #limit + '|' + #cursor")
    public Page page(String metric, BigDecimal min, BigDecimal max, String sic2, int limit, String cursor) {
        MetricRow m = metrics.require("metric", metric);
        if (min != null && max != null && min.compareTo(max) > 0) {
            throw ApiException.invalidField("min", "must not be greater than 'max'");
        }
        BigDecimal afterValue = null;
        Integer afterCik = null;
        if (cursor != null && !cursor.isBlank()) {
            String[] parts = cursors.decode(CursorCodec.Kind.SCREENER, cursor, 2);
            try {
                afterValue = new BigDecimal(parts[0]);
                afterCik = Integer.parseInt(parts[1]);
            } catch (NumberFormatException e) {
                throw ApiException.invalidField("cursor", "cursor is invalid");
            }
        }
        List<ScreenerRow> rows = repository.page(m.metric(), min, max, sic2, afterValue, afterCik, limit + 1);
        String next = null;
        if (rows.size() > limit) {
            rows = rows.subList(0, limit);
            ScreenerRow last = rows.getLast();
            next = cursors.encode(CursorCodec.Kind.SCREENER, last.value().toPlainString(), Integer.toString(last.cik()));
        }
        return new Page(m, List.copyOf(rows), next);
    }
}
