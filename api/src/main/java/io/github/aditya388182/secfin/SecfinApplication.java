package io.github.aditya388182.secfin;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import io.github.aditya388182.secfin.config.SecfinProperties;
import org.springframework.boot.context.properties.EnableConfigurationProperties;

@SpringBootApplication
@EnableConfigurationProperties(SecfinProperties.class)
public class SecfinApplication {

    public static void main(String[] args) {
        SpringApplication.run(SecfinApplication.class, args);
    }
}
