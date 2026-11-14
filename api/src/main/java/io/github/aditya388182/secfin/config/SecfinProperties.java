package io.github.aditya388182.secfin.config;

import java.util.List;
import org.springframework.boot.context.properties.ConfigurationProperties;

/** Application settings (application.yml, prefix "secfin"). Secrets come from the environment only. */
@ConfigurationProperties(prefix = "secfin")
public record SecfinProperties(
        String problemBaseUri,
        long dataVersionRefreshMs,
        String cursorSecret,
        String keySalt,
        RateLimit rateLimit,
        List<String> trustedProxies) {

    public record RateLimit(int anonymousPerMinute, int keyPerMinute, int keysPerIpPerDay) {}
}
