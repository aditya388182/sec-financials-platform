package io.github.aditya388182.secfin.web;

import io.github.aditya388182.secfin.service.DataVersionService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;
import java.util.HexFormat;
import java.util.Map;
import java.util.TreeMap;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.HandlerInterceptor;

/**
 * ETag = "<publish_id>-<sha256(path + sorted query)[0:16]>". The data only changes on a publish, so the ETag is known
 * before any query runs; If-None-Match matches answer 304 here, before the controller (and the database) is reached.
 * Spring's ShallowEtagHeaderFilter would still run the query and hash the body.
 */
@Component
public class EtagInterceptor implements HandlerInterceptor {

    private final DataVersionService version;

    public EtagInterceptor(DataVersionService version) {
        this.version = version;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        if (!"GET".equals(request.getMethod())) {
            return true;
        }
        String etag = etag(version.current(), request.getRequestURI(), request.getParameterMap());
        response.setHeader("ETag", etag);
        response.setHeader("Cache-Control", "public, max-age=60");
        String inm = request.getHeader("If-None-Match");
        if (inm != null && matches(inm, etag)) {
            response.setStatus(HttpServletResponse.SC_NOT_MODIFIED);
            return false;
        }
        return true;
    }

    static String etag(long version, String path, Map<String, String[]> params) {
        StringBuilder sb = new StringBuilder(path).append('?');
        new TreeMap<>(params).forEach((k, v) -> {
            String[] sorted = v.clone();
            Arrays.sort(sorted);
            for (String s : sorted) {
                sb.append(k).append('=').append(s).append('&');
            }
        });
        try {
            byte[] h = MessageDigest.getInstance("SHA-256").digest(sb.toString().getBytes(StandardCharsets.UTF_8));
            return "\"" + version + "-" + HexFormat.of().formatHex(h).substring(0, 16) + "\"";
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    static boolean matches(String ifNoneMatch, String etag) {
        for (String part : ifNoneMatch.split(",")) {
            String p = part.trim();
            if (p.startsWith("W/")) {
                p = p.substring(2);
            }
            if (p.equals(etag) || p.equals("*")) {
                return true;
            }
        }
        return false;
    }
}
