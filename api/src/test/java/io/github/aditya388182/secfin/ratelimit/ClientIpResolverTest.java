package io.github.aditya388182.secfin.ratelimit;

import static org.assertj.core.api.Assertions.assertThat;

import io.github.aditya388182.secfin.config.SecfinProperties;
import java.util.List;
import org.junit.jupiter.api.Test;

class ClientIpResolverTest {

    private final ClientIpResolver resolver = new ClientIpResolver(new SecfinProperties("x", 30000, "s", "salt",
            new SecfinProperties.RateLimit(60, 600, 3), List.of("127.0.0.1/32", "::1/128", "10.0.0.0/8")));

    @Test
    void untrustedPeerIgnoresForwardedFor() {
        assertThat(resolver.resolve("203.0.113.9", "1.2.3.4")).isEqualTo("203.0.113.9");
    }

    @Test
    void trustedProxyUsesRightmostUntrustedHop() {
        // client -> ALB (10.0.1.5) -> nginx (127.0.0.1) -> api; a spoofed first hop is ignored
        assertThat(resolver.resolve("127.0.0.1", "6.6.6.6, 198.51.100.7, 10.0.1.5")).isEqualTo("198.51.100.7");
    }

    @Test
    void allTrustedChainFallsBackToLeftmost() {
        assertThat(resolver.resolve("127.0.0.1", "10.0.0.4, 10.0.0.5")).isEqualTo("10.0.0.4");
    }

    @Test
    void garbageInChainIsNotTrusted() {
        assertThat(resolver.resolve("127.0.0.1", "evil.example.com, 10.0.0.5")).isEqualTo("127.0.0.1");
        assertThat(resolver.resolve("127.0.0.1", "999.1.1.1")).isEqualTo("127.0.0.1");
    }

    @Test
    void ipv6AndCidrBoundaries() {
        assertThat(resolver.isTrusted("::1")).isTrue();
        assertThat(resolver.isTrusted("10.255.255.255")).isTrue();
        assertThat(resolver.isTrusted("11.0.0.0")).isFalse();
        assertThat(resolver.resolve("::1", "2001:db8::1")).isEqualTo("2001:db8::1");
    }

    @Test
    void noHeaderUsesPeer() {
        assertThat(resolver.resolve("127.0.0.1", null)).isEqualTo("127.0.0.1");
    }
}
