package io.github.aditya388182.secfin.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import io.github.aditya388182.secfin.config.SecfinProperties;
import io.github.aditya388182.secfin.domain.ApiException;
import java.util.Base64;
import java.util.List;
import org.junit.jupiter.api.Test;

class CursorCodecTest {

    private final CursorCodec codec = new CursorCodec(new SecfinProperties("x", 30000, "test-secret", "salt",
            new SecfinProperties.RateLimit(60, 600, 3), List.of("127.0.0.1/32")));

    @Test
    void roundTripKeepsUnicodeAndSeparators() {
        String c = codec.encode(CursorCodec.Kind.COMPANIES, "Société, Générale | \u0000 x", "1326801");
        assertThat(codec.decode(CursorCodec.Kind.COMPANIES, c, 2)).containsExactly("Société, Générale | \u0000 x", "1326801");
    }

    @Test
    void tamperedCursorIsRejected() {
        String c = codec.encode(CursorCodec.Kind.COMPANIES, "Apple Inc.", "320193");
        byte[] raw = Base64.getUrlDecoder().decode(c);
        raw[5] ^= 0x01;
        String tampered = Base64.getUrlEncoder().withoutPadding().encodeToString(raw);
        assertThatThrownBy(() -> codec.decode(CursorCodec.Kind.COMPANIES, tampered, 2))
                .isInstanceOf(ApiException.class).extracting("code").isEqualTo("VALIDATION_FAILED");
    }

    @Test
    void garbageAndCrossEndpointCursorsAreRejected() {
        assertThatThrownBy(() -> codec.decode(CursorCodec.Kind.COMPANIES, "not*base64", 2)).isInstanceOf(ApiException.class);
        assertThatThrownBy(() -> codec.decode(CursorCodec.Kind.COMPANIES, "AAAA", 2)).isInstanceOf(ApiException.class);
        String screener = codec.encode(CursorCodec.Kind.SCREENER, "100", "1");
        assertThatThrownBy(() -> codec.decode(CursorCodec.Kind.COMPANIES, screener, 2)).isInstanceOf(ApiException.class);
    }

    @Test
    void cursorFromAnotherSecretIsRejected() {
        CursorCodec other = new CursorCodec(new SecfinProperties("x", 30000, "other-secret", "salt",
                new SecfinProperties.RateLimit(60, 600, 3), List.of()));
        String c = other.encode(CursorCodec.Kind.COMPANIES, "A", "1");
        assertThatThrownBy(() -> codec.decode(CursorCodec.Kind.COMPANIES, c, 2)).isInstanceOf(ApiException.class);
    }
}
