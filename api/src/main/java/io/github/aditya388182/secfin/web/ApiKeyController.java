package io.github.aditya388182.secfin.web;

import io.github.aditya388182.secfin.ratelimit.ClientIpResolver;
import io.github.aditya388182.secfin.service.ApiKeyService;
import io.github.aditya388182.secfin.web.dto.Dtos;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1")
@Tag(name = "API keys")
public class ApiKeyController {

    private final ApiKeyService keys;
    private final ClientIpResolver ips;

    public ApiKeyController(ApiKeyService keys, ClientIpResolver ips) {
        this.keys = keys;
        this.ips = ips;
    }

    @PostMapping("/keys")
    @ResponseStatus(HttpStatus.CREATED)
    @Operation(summary = "Create an API key (shown once; max 3 per IP per day)")
    public Dtos.KeyResponse create(@Valid @RequestBody Dtos.KeyRequest body, HttpServletRequest request) {
        var k = keys.create(body.label().trim(), ips.resolve(request));
        return new Dtos.KeyResponse(k.key(), k.keyPrefix(), k.label(), k.createdAt(), k.requestsPerMinute(),
                "Store this key now: only its SHA-256 hash is kept, so it cannot be shown again.");
    }
}
