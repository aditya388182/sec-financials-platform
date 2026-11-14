package io.github.aditya388182.secfin.ratelimit;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import io.github.aditya388182.secfin.config.SecfinProperties;
import io.github.aditya388182.secfin.domain.ApiException;
import io.github.aditya388182.secfin.service.ApiKeyService;
import io.github.bucket4j.Bandwidth;
import io.github.bucket4j.Bucket;
import io.github.bucket4j.ConsumptionProbe;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.time.Duration;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.TimeUnit;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import org.springframework.web.servlet.HandlerExceptionResolver;

/**
 * Bucket4j token buckets held in Caffeine (one API task in production, so in-memory is enough; with several tasks
 * the buckets would need a shared store such as Redis). Anonymous: N/minute per client IP; X-API-Key: M/minute per key.
 * Adds X-RateLimit-Limit / X-RateLimit-Remaining; over the limit: 429 Problem with Retry-After.
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 20)
public class RateLimitFilter extends OncePerRequestFilter {

    public static final String API_KEY_HEADER = "X-API-Key";
    public static final String CLIENT_IP_ATTR = "secfin.clientIp";

    private final ClientIpResolver ips;
    private final ApiKeyService keys;
    private final SecfinProperties props;
    private final HandlerExceptionResolver errors;
    private final Cache<String, Bucket> buckets = Caffeine.newBuilder()
            .maximumSize(200_000).expireAfterAccess(Duration.ofMinutes(10)).build();

    public RateLimitFilter(ClientIpResolver ips, ApiKeyService keys, SecfinProperties props,
            @Qualifier("handlerExceptionResolver") HandlerExceptionResolver errors) {
        this.ips = ips;
        this.keys = keys;
        this.props = props;
        this.errors = errors;
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        String path = request.getRequestURI();
        return !path.startsWith("/api/v1/") || path.equals("/api/v1/openapi.json");
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String ip = ips.resolve(request);
        request.setAttribute(CLIENT_IP_ATTR, ip);
        String apiKey = request.getHeader(API_KEY_HEADER);
        String bucketKey;
        int limit;
        if (apiKey != null && !apiKey.isBlank()) {
            Optional<ApiKeyService.Principal> p = keys.authenticate(apiKey.trim());
            if (p.isEmpty()) {
                errors.resolveException(request, response, null, new ApiException(HttpStatus.UNAUTHORIZED,
                        "INVALID_API_KEY", "Invalid API key", "The X-API-Key header is not a valid, active key"));
                return;
            }
            bucketKey = "key:" + p.get().id();
            limit = props.rateLimit().keyPerMinute();
        } else {
            bucketKey = "ip:" + ip;
            limit = props.rateLimit().anonymousPerMinute();
        }
        int perMinute = limit;
        Bucket bucket = buckets.get(bucketKey, k -> Bucket.builder()
                .addLimit(Bandwidth.builder().capacity(perMinute).refillGreedy(perMinute, Duration.ofMinutes(1)).build())
                .build());
        ConsumptionProbe probe = bucket.tryConsumeAndReturnRemaining(1);
        response.setHeader("X-RateLimit-Limit", Integer.toString(limit));
        response.setHeader("X-RateLimit-Remaining", Long.toString(probe.getRemainingTokens()));
        if (!probe.isConsumed()) {
            long retry = Math.max(1, TimeUnit.NANOSECONDS.toSeconds(probe.getNanosToWaitForRefill() + 999_999_999L));
            errors.resolveException(request, response, null, new ApiException(HttpStatus.TOO_MANY_REQUESTS,
                    "RATE_LIMITED", "Too many requests", "Rate limit of " + limit + " requests per minute exceeded",
                    Map.of("retry_after_seconds", retry)));
            return;
        }
        chain.doFilter(request, response);
    }
}
