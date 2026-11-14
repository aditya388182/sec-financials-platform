package io.github.aditya388182.secfin.service;

import io.github.aditya388182.secfin.repository.ReferenceRepository;
import java.util.concurrent.atomic.AtomicLong;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

/**
 * The current data version = the latest serving.publish_log.publish_id, refreshed every 30 s. Data only changes when
 * a publish happens, so ETags and cache keys built from it never go stale (old cache entries just age out).
 */
@Service("dataVersion")
public class DataVersionService {

    private static final Logger log = LoggerFactory.getLogger(DataVersionService.class);

    private final ReferenceRepository repository;
    private final AtomicLong current = new AtomicLong(0);

    public DataVersionService(ReferenceRepository repository) {
        this.repository = repository;
    }

    public long current() {
        return current.get();
    }

    @EventListener(ApplicationReadyEvent.class)
    @Scheduled(fixedDelayString = "${secfin.data-version-refresh-ms:30000}", initialDelayString = "${secfin.data-version-refresh-ms:30000}")
    public void refresh() {
        try {
            long v = repository.currentPublishId().orElse(0L);
            long old = current.getAndSet(v);
            if (old != v) {
                log.info("data version changed from {} to {}", old, v);
            }
        } catch (RuntimeException e) {
            log.warn("could not refresh data version: {}", e.getClass().getSimpleName());
        }
    }
}
