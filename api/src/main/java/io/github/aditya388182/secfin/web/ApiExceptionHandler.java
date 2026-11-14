package io.github.aditya388182.secfin.web;

import io.github.aditya388182.secfin.config.SecfinProperties;
import io.github.aditya388182.secfin.domain.ApiException;
import jakarta.servlet.http.HttpServletRequest;
import java.net.URI;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ProblemDetail;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.validation.FieldError;
import org.springframework.web.HttpMediaTypeNotSupportedException;
import org.springframework.web.HttpRequestMethodNotSupportedException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.servlet.resource.NoResourceFoundException;

/** Every error is RFC 9457 Problem Details (application/problem+json) with a stable `code`. Never a stack trace. */
@RestControllerAdvice
@Order(Ordered.HIGHEST_PRECEDENCE)
public class ApiExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(ApiExceptionHandler.class);
    private final String base;

    public ApiExceptionHandler(SecfinProperties props) {
        this.base = props.problemBaseUri();
    }

    @ExceptionHandler(ApiException.class)
    ResponseEntity<ProblemDetail> api(ApiException e, HttpServletRequest req) {
        ResponseEntity.BodyBuilder b = ResponseEntity.status(e.status()).contentType(MediaType.APPLICATION_PROBLEM_JSON);
        Object retry = e.extra().get("retry_after_seconds");
        if (retry != null) {
            b.header(HttpHeaders.RETRY_AFTER, retry.toString());
        }
        return b.body(problem(e.status(), e.code(), e.title(), e.getMessage(), req, e.extra()));
    }

    @ExceptionHandler(HandlerMethodValidationException.class)
    ResponseEntity<ProblemDetail> methodValidation(HandlerMethodValidationException e, HttpServletRequest req) {
        List<ApiException.FieldError> errors = new ArrayList<>();
        e.getParameterValidationResults().forEach(r -> {
            String name = r.getMethodParameter().getParameterName();
            var rp = r.getMethodParameter().getParameterAnnotation(org.springframework.web.bind.annotation.RequestParam.class);
            if (rp != null && !rp.name().isEmpty()) {
                name = rp.name();
            }
            for (var err : r.getResolvableErrors()) {
                errors.add(new ApiException.FieldError(name, err.getDefaultMessage()));
            }
        });
        return validation(errors, req);
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    ResponseEntity<ProblemDetail> bodyValidation(MethodArgumentNotValidException e, HttpServletRequest req) {
        List<ApiException.FieldError> errors = e.getBindingResult().getFieldErrors().stream()
                .map((FieldError f) -> new ApiException.FieldError(f.getField(), f.getDefaultMessage())).toList();
        return validation(errors, req);
    }

    @ExceptionHandler(MethodArgumentTypeMismatchException.class)
    ResponseEntity<ProblemDetail> typeMismatch(MethodArgumentTypeMismatchException e, HttpServletRequest req) {
        String expected = e.getRequiredType() == null ? "a valid value" : switch (e.getRequiredType().getSimpleName()) {
            case "LocalDate" -> "a date YYYY-MM-DD";
            case "BigDecimal" -> "a number";
            case "Integer", "int" -> "an integer";
            default -> "a valid value";
        };
        return validation(List.of(new ApiException.FieldError(e.getName(), "must be " + expected)), req);
    }

    @ExceptionHandler(MissingServletRequestParameterException.class)
    ResponseEntity<ProblemDetail> missing(MissingServletRequestParameterException e, HttpServletRequest req) {
        return validation(List.of(new ApiException.FieldError(e.getParameterName(), "is required")), req);
    }

    @ExceptionHandler(HttpMessageNotReadableException.class)
    ResponseEntity<ProblemDetail> unreadable(HttpMessageNotReadableException e, HttpServletRequest req) {
        return respond(HttpStatus.BAD_REQUEST, "MALFORMED_BODY", "Malformed request body",
                "The request body is not valid JSON for this endpoint", req);
    }

    @ExceptionHandler(NoResourceFoundException.class)
    ResponseEntity<ProblemDetail> noRoute(NoResourceFoundException e, HttpServletRequest req) {
        return respond(HttpStatus.NOT_FOUND, "NOT_FOUND", "Not found", "No endpoint at " + req.getRequestURI(), req);
    }

    @ExceptionHandler(HttpRequestMethodNotSupportedException.class)
    ResponseEntity<ProblemDetail> method(HttpRequestMethodNotSupportedException e, HttpServletRequest req) {
        return respond(HttpStatus.METHOD_NOT_ALLOWED, "METHOD_NOT_ALLOWED", "Method not allowed",
                e.getMethod() + " is not supported here", req);
    }

    @ExceptionHandler(HttpMediaTypeNotSupportedException.class)
    ResponseEntity<ProblemDetail> media(HttpMediaTypeNotSupportedException e, HttpServletRequest req) {
        return respond(HttpStatus.UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_MEDIA_TYPE", "Unsupported media type",
                "Send application/json", req);
    }

    @ExceptionHandler(Exception.class)
    ResponseEntity<ProblemDetail> unexpected(Exception e, HttpServletRequest req) {
        // Class only: exception messages can carry connection strings or user input (D-027).
        log.error("unhandled error on {}: {}", req.getRequestURI(), e.getClass().getName());
        return respond(HttpStatus.INTERNAL_SERVER_ERROR, "INTERNAL_ERROR", "Internal error",
                "Something went wrong. Quote the request id when reporting it.", req);
    }

    private ResponseEntity<ProblemDetail> validation(List<ApiException.FieldError> errors, HttpServletRequest req) {
        return ResponseEntity.badRequest().contentType(MediaType.APPLICATION_PROBLEM_JSON)
                .body(problem(HttpStatus.BAD_REQUEST, "VALIDATION_FAILED", "Invalid request",
                        "One or more parameters are invalid", req, Map.of("errors", errors)));
    }

    private ResponseEntity<ProblemDetail> respond(HttpStatus s, String code, String title, String detail,
            HttpServletRequest req) {
        return ResponseEntity.status(s).contentType(MediaType.APPLICATION_PROBLEM_JSON)
                .body(problem(s, code, title, detail, req, Map.of()));
    }

    private ProblemDetail problem(HttpStatus s, String code, String title, String detail, HttpServletRequest req,
            Map<String, Object> extra) {
        ProblemDetail p = ProblemDetail.forStatusAndDetail(s, detail);
        p.setType(URI.create(base + "#" + code.toLowerCase(Locale.ROOT).replace('_', '-')));
        p.setTitle(title);
        p.setInstance(URI.create(req.getRequestURI()));
        p.setProperty("code", code);
        Object rid = req.getAttribute("secfin.requestId");
        if (rid != null) {
            p.setProperty("request_id", rid);
        }
        extra.forEach(p::setProperty);
        return p;
    }
}
