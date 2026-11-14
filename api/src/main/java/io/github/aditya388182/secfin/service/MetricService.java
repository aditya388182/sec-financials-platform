package io.github.aditya388182.secfin.service;

import io.github.aditya388182.secfin.domain.ApiException;
import io.github.aditya388182.secfin.domain.Models.MetricRow;
import io.github.aditya388182.secfin.repository.ReferenceRepository;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.stereotype.Service;

@Service
public class MetricService {

    private final ReferenceRepository repository;

    public MetricService(ReferenceRepository repository) {
        this.repository = repository;
    }

    @Cacheable(cacheNames = "metrics", key = "@dataVersion.current()")
    public List<MetricRow> all() {
        return repository.metrics();
    }

    public Map<String, MetricRow> byName() {
        Map<String, MetricRow> m = new LinkedHashMap<>();
        all().forEach(r -> m.put(r.metric(), r));
        return m;
    }

    public MetricRow require(String field, String metric) {
        MetricRow r = byName().get(metric);
        if (r == null) {
            throw ApiException.invalidField(field, "unknown metric '" + metric + "'; see GET /api/v1/metrics");
        }
        return r;
    }

    /** Parse "a,b,c" into 1..12 known metrics (all 12 when blank), preserving the definition order. */
    public List<MetricRow> parseList(String field, String csv) {
        Map<String, MetricRow> known = byName();
        if (csv == null || csv.isBlank()) {
            return new ArrayList<>(known.values());
        }
        List<String> names = List.of(csv.split(",")).stream().map(String::trim).filter(s -> !s.isEmpty()).toList();
        if (names.isEmpty() || names.size() > known.size()) {
            throw ApiException.invalidField(field, "between 1 and " + known.size() + " metrics");
        }
        List<String> unknown = names.stream().filter(n -> !known.containsKey(n)).toList();
        if (!unknown.isEmpty()) {
            throw ApiException.invalidField(field, "unknown metrics " + unknown + "; see GET /api/v1/metrics");
        }
        return known.values().stream().filter(r -> names.contains(r.metric())).toList();
    }
}
