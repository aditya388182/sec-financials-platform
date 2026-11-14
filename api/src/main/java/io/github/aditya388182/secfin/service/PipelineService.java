package io.github.aditya388182.secfin.service;

import io.github.aditya388182.secfin.domain.Models.CoverageRow;
import io.github.aditya388182.secfin.domain.Models.PublishRow;
import io.github.aditya388182.secfin.domain.Models.RunRow;
import io.github.aditya388182.secfin.repository.ReferenceRepository;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.stereotype.Service;

/** Pipeline status (runs, current data version, freshness) and coverage. */
@Service
public class PipelineService {

    public record Status(long dataVersion, Optional<PublishRow> publish, List<RunRow> runs,
            Optional<RunRow> lastSuccess, Long hoursSinceLastSuccess) {}

    public record Coverage(long dataVersion, List<CoverageRow> perMetric, Optional<PublishRow> publish) {}

    private final ReferenceRepository repository;
    private final DataVersionService version;
    private final Clock clock;

    public PipelineService(ReferenceRepository repository, DataVersionService version, Clock clock) {
        this.repository = repository;
        this.version = version;
        this.clock = clock;
    }

    /** Not cached: runs change without a publish ("no new filings"). */
    public Status status() {
        List<RunRow> runs = repository.recentRuns(14);
        Optional<RunRow> lastSuccess = runs.stream()
                .filter(r -> r.finishedAt() != null && ("success".equals(r.status()) || "no_new_filings".equals(r.status())))
                .findFirst();
        Long hours = lastSuccess.map(r -> Duration.between(r.finishedAt(), Instant.now(clock)).toHours()).orElse(null);
        return new Status(version.current(), repository.latestPublish(), runs, lastSuccess, hours);
    }

    @Cacheable(cacheNames = "coverage", key = "@dataVersion.current()")
    public Coverage coverage() {
        return new Coverage(version.current(), repository.coverageByMetric(), repository.latestPublish());
    }
}
