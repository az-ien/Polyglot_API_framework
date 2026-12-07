package com.framework.base;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.restassured.RestAssured;
import io.restassured.filter.Filter;
import io.restassured.filter.FilterContext;
import io.restassured.http.Header;
import io.restassured.response.Response;
import io.restassured.specification.FilterableRequestSpecification;
import io.restassured.specification.FilterableResponseSpecification;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.api.extension.ExtensionContext;
import org.junit.jupiter.api.extension.TestExecutionExceptionHandler;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import java.util.stream.Collectors;

/**
 * Shared target configuration and the failure hook that appends the last HTTP
 * exchange to the assertion that failed the test.
 */
@ExtendWith(BaseApiTest.HttpFailureExtension.class)
public abstract class BaseApiTest {
    private static final ObjectMapper MAPPER = new ObjectMapper();
    private static final ThreadLocal<String> LAST_EXCHANGE = new ThreadLocal<>();
    private static final int BODY_LIMIT = 2_000;

    private JsonNode environment;

    @BeforeEach
    void configureClient() throws IOException {
        LAST_EXCHANGE.remove();
        environment = loadEnvironment();
        RestAssured.reset();
        RestAssured.baseURI = text(environment, "baseUrl");
        RestAssured.filters(new ExchangeCaptureFilter());
    }

    @AfterEach
    void clearExchange() {
        LAST_EXCHANGE.remove();
    }

    protected JsonNode environment() {
        return environment;
    }

    protected static Path frameworkRoot() throws IOException {
        Path dir = Path.of("").toAbsolutePath();
        for (int attempt = 0; attempt < 8 && dir != null; attempt++) {
            if (Files.exists(dir.resolve("specs").resolve("environments.json"))) {
                return dir;
            }
            dir = dir.getParent();
        }
        throw new IOException("Unable to locate specs/environments.json from " + Path.of("").toAbsolutePath());
    }

    protected static String text(JsonNode node, String field) {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            throw new IllegalStateException("Missing environment field '" + field + "'");
        }
        return value.asText();
    }

    private static JsonNode loadEnvironment() throws IOException {
        JsonNode document = MAPPER.readTree(frameworkRoot().resolve("specs").resolve("environments.json").toFile());
        String selected = System.getenv().getOrDefault("API_ENV", document.path("activeEnvironment").asText());
        JsonNode environment = document.path("environments").path(selected);
        if (environment.isMissingNode() || environment.isNull()) {
            throw new IOException("Environment '" + selected + "' is not defined in specs/environments.json");
        }
        String baseUrl = System.getenv("API_BASE_URL");
        if (baseUrl != null && !baseUrl.isBlank()) {
            ((com.fasterxml.jackson.databind.node.ObjectNode) environment).put("baseUrl", baseUrl);
        }
        return environment;
    }

    static final class HttpFailureExtension implements TestExecutionExceptionHandler {
        @Override
        public void handleTestExecutionException(ExtensionContext context, Throwable throwable) throws Throwable {
            String exchange = LAST_EXCHANGE.get();
            if (exchange == null || exchange.isBlank()) {
                throw throwable;
            }
            String original = throwable.getMessage() == null ? throwable.toString() : throwable.getMessage();
            AssertionError enriched = new AssertionError(original + "\n\n----- HTTP exchange -----\n" + exchange, throwable);
            enriched.setStackTrace(throwable.getStackTrace());
            throw enriched;
        }
    }

    static final class ExchangeCaptureFilter implements Filter {
        @Override
        public Response filter(
                FilterableRequestSpecification requestSpec,
                FilterableResponseSpecification responseSpec,
                FilterContext ctx) {
            Response response = ctx.next(requestSpec, responseSpec);
            LAST_EXCHANGE.set(render(requestSpec, response));
            return response;
        }

        private static String render(FilterableRequestSpecification requestSpec, Response response) {
            String headers = requestSpec.getHeaders().asList().stream()
                    .map(ExchangeCaptureFilter::renderHeader)
                    .collect(Collectors.joining("\n"));
            Object requestBody = requestSpec.getBody();
            return """
                    %s %s
                    %s
                    request_body: %s
                    status: %d
                    response_body: %s
                    """.formatted(
                    requestSpec.getMethod(),
                    requestSpec.getURI(),
                    headers,
                    redact(requestBody == null ? "" : String.valueOf(requestBody)),
                    response.getStatusCode(),
                    redact(truncate(response.asString())));
        }

        private static String renderHeader(Header header) {
            if ("authorization".equals(header.getName().toLowerCase(Locale.ROOT))) {
                return header.getName() + ": [redacted]";
            }
            return header.getName() + ": " + header.getValue();
        }

        private static String truncate(String value) {
            if (value == null) {
                return "";
            }
            return value.length() <= BODY_LIMIT ? value : value.substring(0, BODY_LIMIT) + "...";
        }

        private static String redact(String value) {
            return value.replaceAll(
                    "(?i)(\\\"(?:accessToken|refreshToken|password|token)\\\"\\s*:\\s*\\\")([^\\\"]*)(\\\")",
                    "$1[redacted]$3");
        }
    }
}
