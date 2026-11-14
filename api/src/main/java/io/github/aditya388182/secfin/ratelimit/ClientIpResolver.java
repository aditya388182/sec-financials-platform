package io.github.aditya388182.secfin.ratelimit;

import io.github.aditya388182.secfin.config.SecfinProperties;
import jakarta.servlet.http.HttpServletRequest;
import java.net.InetAddress;
import java.net.UnknownHostException;
import java.util.List;
import java.util.regex.Pattern;
import org.springframework.stereotype.Component;

/**
 * The client IP for rate limiting and key quotas. X-Forwarded-For is used ONLY when the direct peer is a trusted proxy
 * (nginx in the same task, the ALB inside the VPC); then the list is walked from the right, skipping trusted proxies,
 * and the first untrusted address is the client. A client cannot spoof its IP by sending its own X-Forwarded-For.
 */
@Component
public class ClientIpResolver {

    private static final Pattern IPV4 = Pattern.compile("^(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})$");
    private static final Pattern IPV6 = Pattern.compile("^[0-9a-fA-F:.]{2,45}$");

    private final List<Cidr> trusted;

    public ClientIpResolver(SecfinProperties props) {
        this.trusted = props.trustedProxies().stream().map(String::trim).filter(s -> !s.isEmpty()).map(Cidr::parse)
                .toList();
    }

    public String resolve(HttpServletRequest request) {
        return resolve(request.getRemoteAddr(), request.getHeader("X-Forwarded-For"));
    }

    public String resolve(String remoteAddr, String forwardedFor) {
        if (!isTrusted(remoteAddr) || forwardedFor == null || forwardedFor.isBlank()) {
            return remoteAddr;
        }
        String[] hops = forwardedFor.split(",");
        String leftmostValid = null;
        for (int i = hops.length - 1; i >= 0; i--) {
            String hop = hops[i].trim();
            byte[] addr = parse(hop);
            if (addr == null) {
                return remoteAddr; // garbage in the chain: do not trust any of it
            }
            leftmostValid = hop;
            if (!isTrusted(addr)) {
                return hop;
            }
        }
        return leftmostValid != null ? leftmostValid : remoteAddr;
    }

    boolean isTrusted(String ip) {
        byte[] addr = parse(ip);
        return addr != null && isTrusted(addr);
    }

    private boolean isTrusted(byte[] addr) {
        return trusted.stream().anyMatch(c -> c.contains(addr));
    }

    /** Parses an IP literal without DNS; returns null for anything that is not one. */
    static byte[] parse(String s) {
        if (s == null) {
            return null;
        }
        var m = IPV4.matcher(s);
        if (m.matches()) {
            byte[] b = new byte[4];
            for (int i = 0; i < 4; i++) {
                int v = Integer.parseInt(m.group(i + 1));
                if (v > 255) {
                    return null;
                }
                b[i] = (byte) v;
            }
            return b;
        }
        if (s.contains(":") && IPV6.matcher(s).matches()) {
            try {
                return InetAddress.getByName(s).getAddress(); // a literal: no lookup happens
            } catch (UnknownHostException e) {
                return null;
            }
        }
        return null;
    }

    record Cidr(byte[] network, int prefix) {
        static Cidr parse(String cidr) {
            String[] parts = cidr.split("/");
            byte[] net = ClientIpResolver.parse(parts[0]);
            if (net == null) {
                throw new IllegalArgumentException("invalid trusted proxy " + cidr);
            }
            int prefix = parts.length > 1 ? Integer.parseInt(parts[1]) : net.length * 8;
            return new Cidr(net, prefix);
        }

        boolean contains(byte[] addr) {
            if (addr.length != network.length) {
                return false;
            }
            int full = prefix / 8;
            for (int i = 0; i < full; i++) {
                if (addr[i] != network[i]) {
                    return false;
                }
            }
            int rest = prefix % 8;
            if (rest == 0) {
                return true;
            }
            int mask = 0xFF << (8 - rest) & 0xFF;
            return (addr[full] & mask) == (network[full] & mask);
        }
    }
}
