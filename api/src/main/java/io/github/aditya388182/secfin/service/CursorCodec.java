package io.github.aditya388182.secfin.service;

import io.github.aditya388182.secfin.config.SecfinProperties;
import io.github.aditya388182.secfin.domain.ApiException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Base64;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import org.springframework.stereotype.Component;

/**
 * Keyset cursors: base64url( version byte | kind byte | payload | HMAC-SHA256[0:12] ). The HMAC makes a tampered or
 * forged cursor detectable (400 Problem). Payload = the last row's sort keys as length-prefixed UTF-8 strings.
 */
@Component
public class CursorCodec {

    static final byte VERSION = 1;
    private static final int MAC_BYTES = 12;

    public enum Kind { COMPANIES, SCREENER }

    private final byte[] key;

    public CursorCodec(SecfinProperties props) {
        String secret = props.cursorSecret();
        if (secret == null || secret.isBlank()) {
            byte[] random = new byte[32];
            new SecureRandom().nextBytes(random);
            this.key = random; // cursors then only survive until restart; set SECFIN_CURSOR_SECRET in production
        } else {
            this.key = secret.getBytes(StandardCharsets.UTF_8);
        }
    }

    public String encode(Kind kind, String... parts) {
        ByteBuffer buf = ByteBuffer.allocate(2 + Arrays.stream(parts).mapToInt(p -> 4 + utf8(p).length).sum());
        buf.put(VERSION).put((byte) kind.ordinal());
        for (String p : parts) {
            byte[] b = utf8(p);
            buf.putInt(b.length).put(b);
        }
        byte[] body = buf.array();
        byte[] out = Arrays.copyOf(body, body.length + MAC_BYTES);
        System.arraycopy(mac(body), 0, out, body.length, MAC_BYTES);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(out);
    }

    public String[] decode(Kind kind, String cursor, int expectedParts) {
        try {
            byte[] raw = Base64.getUrlDecoder().decode(cursor);
            if (raw.length < 2 + MAC_BYTES) {
                throw invalid();
            }
            byte[] body = Arrays.copyOf(raw, raw.length - MAC_BYTES);
            byte[] tag = Arrays.copyOfRange(raw, raw.length - MAC_BYTES, raw.length);
            if (!MessageDigest.isEqual(tag, Arrays.copyOf(mac(body), MAC_BYTES))) {
                throw invalid();
            }
            ByteBuffer buf = ByteBuffer.wrap(body);
            if (buf.get() != VERSION || buf.get() != (byte) kind.ordinal()) {
                throw invalid();
            }
            String[] parts = new String[expectedParts];
            for (int i = 0; i < expectedParts; i++) {
                int len = buf.getInt();
                if (len < 0 || len > buf.remaining()) {
                    throw invalid();
                }
                byte[] b = new byte[len];
                buf.get(b);
                parts[i] = new String(b, StandardCharsets.UTF_8);
            }
            if (buf.hasRemaining()) {
                throw invalid();
            }
            return parts;
        } catch (IllegalArgumentException | java.nio.BufferUnderflowException e) {
            throw invalid();
        }
    }

    private static ApiException invalid() {
        return ApiException.invalidField("cursor", "cursor is invalid or was modified; use next_cursor as returned");
    }

    private byte[] mac(byte[] body) {
        try {
            Mac m = Mac.getInstance("HmacSHA256");
            m.init(new SecretKeySpec(key, "HmacSHA256"));
            return m.doFinal(body);
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("HmacSHA256 unavailable", e);
        }
    }

    private static byte[] utf8(String s) {
        return s.getBytes(StandardCharsets.UTF_8);
    }
}
