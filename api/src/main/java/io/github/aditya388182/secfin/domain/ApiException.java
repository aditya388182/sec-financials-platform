package io.github.aditya388182.secfin.domain;

import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;

/** A request that cannot be served, rendered as an RFC 9457 Problem Details response. */
public class ApiException extends RuntimeException {

    private final HttpStatus status;
    private final String code;
    private final String title;
    private final transient Map<String, Object> extra;

    public ApiException(HttpStatus status, String code, String title, String detail) {
        this(status, code, title, detail, Map.of());
    }

    public ApiException(HttpStatus status, String code, String title, String detail, Map<String, Object> extra) {
        super(detail);
        this.status = status;
        this.code = code;
        this.title = title;
        this.extra = extra;
    }

    public static ApiException notFound(String code, String detail) {
        return new ApiException(HttpStatus.NOT_FOUND, code, "Not found", detail);
    }

    public static ApiException badRequest(String code, String detail) {
        return new ApiException(HttpStatus.BAD_REQUEST, code, "Bad request", detail);
    }

    public static ApiException invalidField(String field, String message) {
        return new ApiException(HttpStatus.BAD_REQUEST, "VALIDATION_FAILED", "Invalid request",
                "One or more parameters are invalid", Map.of("errors", List.of(new FieldError(field, message))));
    }

    public HttpStatus status() {
        return status;
    }

    public String code() {
        return code;
    }

    public String title() {
        return title;
    }

    public Map<String, Object> extra() {
        return extra;
    }

    public record FieldError(String field, String message) {}
}
