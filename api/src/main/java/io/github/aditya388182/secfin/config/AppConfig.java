package io.github.aditya388182.secfin.config;

import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import io.swagger.v3.oas.models.info.License;
import java.time.Clock;
import org.springframework.cache.annotation.EnableCaching;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;

@Configuration
@EnableCaching
@EnableScheduling
public class AppConfig {

    @Bean
    Clock clock() {
        return Clock.systemUTC();
    }

    @Bean
    OpenAPI secfinOpenApi() {
        return new OpenAPI().info(new Info()
                .title("SEC Financials API")
                .version("v1")
                .description("Quarterly and annual financials for about 500 large US companies, built from SEC EDGAR "
                        + "XBRL data. Errors are RFC 9457 Problem Details. Anonymous: 60 requests/minute per IP; "
                        + "with X-API-Key: 600/minute.")
                .license(new License().name("Data: SEC EDGAR (US government work)")));
    }
}
