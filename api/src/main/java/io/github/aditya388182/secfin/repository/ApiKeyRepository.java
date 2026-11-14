package io.github.aditya388182.secfin.repository;

import io.github.aditya388182.secfin.domain.ApiKey;
import java.time.Instant;
import java.util.Optional;
import org.springframework.data.jdbc.repository.query.Modifying;
import org.springframework.data.jdbc.repository.query.Query;
import org.springframework.data.repository.ListCrudRepository;

/** Spring Data JDBC repository for app.api_keys. */
public interface ApiKeyRepository extends ListCrudRepository<ApiKey, Long> {

    /** Index: api_keys_sha256_idx. */
    Optional<ApiKey> findByKeySha256(String keySha256);

    /** Index: api_keys_ip_created_idx. */
    @Query("select count(*) from app.api_keys where created_ip_hash = :ipHash and created_at > :since")
    long countCreatedSince(String ipHash, Instant since);

    /** Index: api_keys_ip_created_idx. */
    @Query("select min(created_at) from app.api_keys where created_ip_hash = :ipHash and created_at > :since")
    Optional<Instant> oldestCreatedSince(String ipHash, Instant since);

    /** Primary key. */
    @Modifying
    @Query("update app.api_keys set last_used_at = :at where id = :id")
    void touch(long id, Instant at);
}
