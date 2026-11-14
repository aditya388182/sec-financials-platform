package io.github.aditya388182.secfin.domain;

import java.time.Instant;
import org.springframework.data.annotation.Id;
import org.springframework.data.relational.core.mapping.Table;

/** app.api_keys row (Spring Data JDBC entity). Only the SHA-256 of the key is stored. */
@Table(schema = "app", name = "api_keys")
public record ApiKey(
        @Id Long id,
        String keyPrefix,
        String keySha256,
        String label,
        Instant createdAt,
        String createdIpHash,
        Instant lastUsedAt,
        boolean revoked) {}
