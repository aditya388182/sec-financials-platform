package io.github.aditya388182.secfin.service;

import io.github.aditya388182.secfin.domain.ApiException;
import io.github.aditya388182.secfin.domain.Models.CompanyCoverageRow;
import io.github.aditya388182.secfin.domain.Models.CompanyRow;
import io.github.aditya388182.secfin.domain.Models.NameRow;
import io.github.aditya388182.secfin.repository.CompanyRepository;
import java.util.List;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.stereotype.Service;

@Service
public class CompanyService {

    public record Page(List<CompanyRow> items, String nextCursor) {}

    public record Profile(CompanyRow company, List<NameRow> names, List<CompanyCoverageRow> coverage) {}

    private final CompanyRepository repository;
    private final CursorCodec cursors;

    public CompanyService(CompanyRepository repository, CursorCodec cursors) {
        this.repository = repository;
        this.cursors = cursors;
    }

    @Cacheable(cacheNames = "companies", key = "@dataVersion.current() + '|' + #q + '|' + #limit + '|' + #cursor")
    public Page search(String q, int limit, String cursor) {
        String afterName = null;
        Integer afterCik = null;
        if (cursor != null && !cursor.isBlank()) {
            String[] parts = cursors.decode(CursorCodec.Kind.COMPANIES, cursor, 2);
            afterName = parts[0];
            afterCik = parseInt(parts[1]);
        }
        List<CompanyRow> rows = repository.search(q == null ? "" : q.trim(), afterName, afterCik, limit + 1);
        String next = null;
        if (rows.size() > limit) {
            rows = rows.subList(0, limit);
            CompanyRow last = rows.getLast();
            next = cursors.encode(CursorCodec.Kind.COMPANIES, last.name(), Integer.toString(last.cik()));
        }
        return new Page(List.copyOf(rows), next);
    }

    /** Resolve a ticker (case-insensitive) or a numeric CIK. */
    public CompanyRow resolve(String tickerOrCik) {
        var found = tickerOrCik.chars().allMatch(Character::isDigit) && !tickerOrCik.isEmpty()
                ? repository.findByCik(parseInt(tickerOrCik))
                : repository.findByTicker(tickerOrCik);
        return found.orElseThrow(() -> ApiException.notFound("COMPANY_NOT_FOUND",
                "No company with ticker or CIK '" + tickerOrCik + "' in the universe"));
    }

    @Cacheable(cacheNames = "company", key = "@dataVersion.current() + '|' + #tickerOrCik.toLowerCase()")
    public Profile profile(String tickerOrCik) {
        CompanyRow c = resolve(tickerOrCik);
        return new Profile(c, repository.names(c.cik()), repository.coverage(c.cik()));
    }

    private static int parseInt(String s) {
        try {
            return Integer.parseInt(s);
        } catch (NumberFormatException e) {
            throw ApiException.invalidField("cursor", "cursor is invalid");
        }
    }
}
