package io.github.aditya388182.secfin.web;

import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

@Configuration
public class WebConfig implements WebMvcConfigurer {

    private final EtagInterceptor etags;

    public WebConfig(EtagInterceptor etags) {
        this.etags = etags;
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        // Data endpoints only: pipeline status changes without a publish, keys are POST.
        registry.addInterceptor(etags).addPathPatterns("/api/v1/**")
                .excludePathPatterns("/api/v1/pipeline/**", "/api/v1/keys", "/api/v1/openapi.json", "/api/v1/openapi.json/**");
    }
}
