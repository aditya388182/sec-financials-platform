package io.github.aditya388182.secfin.service;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import io.github.aditya388182.secfin.config.SecfinProperties;
import io.github.aditya388182.secfin.domain.ApiException;
import io.github.aditya388182.secfin.domain.ApiKey;
import io.github.aditya388182.secfin.repository.ApiKeyRepository;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;
import java.util.Map;
import java.util.Optional;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

/** Self-serve API keys. Only SHA-256 hashes are stored; the key itself is returned once. */
@Service
public class ApiKeyService {

    public record CreatedKey(String key, String keyPrefix, String label, Instant createdAt, int requestsPerMinute) {}

    public record Principal(long id, String keyPrefix) {}

    private static final String PREFIX = "sfk_";
    private final SecureRandom random = new SecureRandom();
    private final ApiKeyRepository repository;
    private final SecfinProperties props;
    private final Clock clock;
    // sha256 -> principal (or empty for unknown/revoked keys); keeps authentication off the database
    private final Cache<String, Optional<Principal>> lookups = Caffeine.newBuilder()
            .maximumSize(10_000).expireAfterWrite(Duration.ofMinutes(5)).build();
    private final Cache<Long, Instant> touched = Caffeine.newBuilder()
            .maximumSize(10_000).expireAfterWrite(Duration.ofMinutes(1)).build();

    public ApiKeyService(ApiKeyRepository repository, SecfinProperties props, Clock clock) {
        this.repository = repository;
        this.props = props;
        this.clock = clock;
    }

    public CreatedKey create(String label, String clientIp) {
        Instant now = Instant.now(clock);
        String ipHash = sha256(props.keySalt() + "|" + clientIp);
        Instant since = now.minus(Duration.ofDays(1));
        int max = props.rateLimit().keysPerIpPerDay();
        if (repository.countCreatedSince(ipHash, since) >= max) {
            Instant oldest = repository.oldestCreatedSince(ipHash, since).orElse(now);
            long retry = Math.max(1, Duration.between(now, oldest.plus(Duration.ofDays(1))).toSeconds());
            throw new ApiException(HttpStatus.TOO_MANY_REQUESTS, "KEY_LIMIT", "Too many API keys",
                    "At most " + max + " keys per IP address per day", Map.of("retry_after_seconds", retry));
        }
        byte[] secret = new byte[30];
        random.nextBytes(secret);
        String key = PREFIX + Base64.getUrlEncoder().withoutPadding().encodeToString(secret);
        String prefix = key.substring(0, PREFIX.length() + 6);
        repository.save(new ApiKey(null, prefix, sha256(key), label, now, ipHash, null, false));
        return new CreatedKey(key, prefix, label, now, props.rateLimit().keyPerMinute());
    }

    public Optional<Principal> authenticate(String key) {
        if (key == null || !key.startsWith(PREFIX) || key.length() > 128) {
            return Optional.empty();
        }
        String hash = sha256(key);
        Optional<Principal> p = lookups.get(hash, h -> repository.findByKeySha256(h)
                .filter(k -> !k.revoked()).map(k -> new Principal(k.id(), k.keyPrefix())));
        p.ifPresent(principal -> {
            if (touched.getIfPresent(principal.id()) == null) {
                Instant now = Instant.now(clock);
                touched.put(principal.id(), now);
                repository.touch(principal.id(), now);
            }
        });
        return p;
    }

    static String sha256(String s) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(s.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
