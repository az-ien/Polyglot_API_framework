package com.framework.functional;

import com.fasterxml.jackson.databind.JsonNode;
import com.framework.base.BaseApiTest;
import com.framework.base.ContractCatalog;
import io.restassured.http.ContentType;
import io.restassured.response.Response;
import io.restassured.specification.RequestSpecification;
import org.junit.jupiter.api.Assumptions;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;
import java.util.stream.Stream;

import static io.restassured.RestAssured.given;
import static io.restassured.module.jsv.JsonSchemaValidator.matchesJsonSchema;
import static org.assertj.core.api.Assertions.assertThat;

class ScenarioDrivenTest extends BaseApiTest {
    private static ContractCatalog catalog;

    @BeforeAll
    static void loadCatalog() throws IOException {
        catalog = ContractCatalog.load();
    }

    @Test
    void loginMatchesTheScenario() {
        Assumptions.assumeTrue(catalog.scenarios().path("login").hasNonNull("operationId"), "this scenario has no login");
        performLogin(authVariables());
    }

    @Test
    void smokeCallsMatchTheScenario() throws IOException {
        Map<String, Object> saved = authVariables();
        Map<String, String> headers = new HashMap<>();
        JsonNode auth = catalog.scenarios().path("auth");
        if (auth.hasNonNull("header") && catalog.scenarios().path("login").hasNonNull("operationId")) {
            performLogin(saved);
            Object value = ContractCatalog.substitute(auth.get("value"), saved);
            String scheme = auth.path("scheme").asText("");
            headers.put(auth.path("header").asText(), scheme.isBlank() ? String.valueOf(value) : scheme + " " + value);
        }
        for (JsonNode step : catalog.scenarios().path("smoke")) {
            ContractCatalog.Operation operation = catalog.operation(step.path("operationId").asText());
            Map<String, Object> pathParams = mapOf(step.path("path"), saved);
            Map<String, Object> query = mapOf(step.path("query"), saved);
            Object body = ContractCatalog.substitute(step.get("body"), saved);
            String requestPath = ContractCatalog.applyPath(operation.path(), pathParams);

            RequestSpecification request = given().queryParams(query).headers(headers);
            if (body != null) {
                request = request.contentType(ContentType.JSON).body(body);
            }
            Response response = request.when().request(operation.method(), requestPath).then().extract().response();
            JsonNode expectation = step.path("expect");
            assertThat(response.statusCode())
                    .as(step.path("id").asText())
                    .isEqualTo(expectation.path("status").asInt());

            if (!expectation.hasNonNull("bodyContains")) {
                Object parsed = response.jsonPath().get();
                assertShape(expectation, parsed, saved);
                String schema = catalog.responseSchemaJson(operation.operationId());
                if (schema != null) {
                    response.then().body(matchesJsonSchema(schema));
                }
                step.path("save").fields().forEachRemaining(entry ->
                        saved.put(entry.getKey(), ContractCatalog.readPath(parsed, entry.getValue().asText())));
            }
        }
    }

    @Test
    void pactFileDescribesTheScenarioOperation() throws IOException {
        ContractCatalog.Operation operation = catalog.operation(catalog.scenarios().path("pact").path("operationId").asText());
        JsonNode pact = readPact(catalog.provider());
        assertThat(pact.path("consumer").path("name").asText()).isEqualTo(catalog.consumer());
        boolean described = false;
        for (JsonNode interaction : pact.path("interactions")) {
            JsonNode request = interaction.path("request");
            if (operation.method().equalsIgnoreCase(request.path("method").asText())
                    && operation.path().equals(requestPath(request))) {
                described = true;
                assertThat(interaction.path("response").path("status").asInt()).isEqualTo(200);
            }
        }
        assertThat(described).as("pact describes " + operation.method() + " " + operation.path()).isTrue();
    }

    private Map<String, Object> performLogin(Map<String, Object> saved) {
        JsonNode login = catalog.scenarios().path("login");
        ContractCatalog.Operation operation = catalog.operation(login.path("operationId").asText());
        Object body = login.has("body") ? ContractCatalog.substitute(login.get("body"), saved) : null;
        Map<String, Object> query = new HashMap<>();
        if (body == null) {
            query.putAll(credentials(operation));
        }
        query.putAll(mapOf(login.path("query"), saved));

        RequestSpecification request = given().queryParams(query);
        if (body != null) {
            request = request.contentType(ContentType.JSON).body(body);
        }
        Response response = request.when().request(operation.method(), operation.path()).then().extract().response();
        JsonNode success = login.path("success");
        assertThat(response.statusCode()).isEqualTo(success.path("status").asInt());
        if (success.hasNonNull("bodyContains")) {
            assertThat(response.asString().toLowerCase()).contains(success.path("bodyContains").asText().toLowerCase());
            return saved;
        }
        Object parsed = response.jsonPath().get();
        assertShape(success, parsed, saved);
        login.path("save").fields().forEachRemaining(entry ->
                saved.put(entry.getKey(), ContractCatalog.readPath(parsed, entry.getValue().asText())));
        return saved;
    }

    private Map<String, Object> authVariables() {
        Map<String, Object> saved = new HashMap<>();
        JsonNode auth = environment().path("auth");
        if (auth.isObject()) {
            if (auth.hasNonNull("username")) {
                saved.put("auth.username", auth.get("username").asText());
            }
            if (auth.hasNonNull("password")) {
                saved.put("auth.password", auth.get("password").asText());
            }
        }
        return saved;
    }

    private Map<String, Object> credentials(ContractCatalog.Operation operation) {
        Map<String, Object> query = new HashMap<>();
        JsonNode auth = environment().path("auth");
        if (!auth.isObject()) {
            return query;
        }
        JsonNode parameters = catalogParameters(operation);
        for (JsonNode parameter : parameters) {
            if (!"query".equals(parameter.path("in").asText())) {
                continue;
            }
            if ("username".equals(parameter.path("name").asText())) {
                query.put("username", text(environment().path("auth"), "username"));
            }
            if ("password".equals(parameter.path("name").asText())) {
                query.put("password", text(environment().path("auth"), "password"));
            }
        }
        return query;
    }

    private JsonNode catalogParameters(ContractCatalog.Operation operation) {
        try {
            JsonNode spec = com.fasterxml.jackson.dataformat.yaml.YAMLMapper.builder().build()
                    .readTree(frameworkRoot().resolve("specs").resolve("openapi.yaml").toFile());
            return spec.path("paths").path(operation.path()).path(operation.method().toLowerCase()).path("parameters");
        } catch (IOException exception) {
            throw new IllegalStateException(exception);
        }
    }

    @SuppressWarnings("unchecked")
    private static void assertShape(JsonNode expectation, Object parsed, Map<String, Object> saved) {
        if ("array".equals(expectation.path("kind").asText())) {
            assertThat(parsed).isInstanceOf(java.util.List.class);
            java.util.List<Map<String, Object>> items = (java.util.List<Map<String, Object>>) parsed;
            assertThat(items.size()).isGreaterThanOrEqualTo(expectation.path("minItems").asInt(1));
            for (JsonNode field : expectation.path("itemsRequired")) {
                assertThat(items.get(0)).containsKey(field.asText());
            }
        }
        if ("object".equals(expectation.path("kind").asText()) || expectation.path("required").isArray()) {
            assertThat(parsed).isInstanceOf(Map.class);
            Map<String, Object> record = (Map<String, Object>) parsed;
            for (JsonNode field : expectation.path("required")) {
                assertThat(record).containsKey(field.asText());
            }
            Object expectedEquals = ContractCatalog.substitute(expectation.get("equals"), saved);
            if (expectedEquals instanceof Map<?, ?> expected) {
                expected.forEach((field, value) -> assertThat(String.valueOf(record.get(field))).isEqualTo(String.valueOf(value)));
            }
        }
    }

    private static Map<String, Object> mapOf(JsonNode node, Map<String, Object> saved) {
        Object substituted = ContractCatalog.substitute(node, saved);
        if (substituted instanceof Map<?, ?> map) {
            Map<String, Object> copy = new HashMap<>();
            map.forEach((key, value) -> copy.put(String.valueOf(key), value));
            return copy;
        }
        return Map.of();
    }

    private static JsonNode readPact(String provider) throws IOException {
        Path pactDir = frameworkRoot().resolve("shared-data").resolve("pacts");
        try (Stream<Path> listing = Files.list(pactDir)) {
            for (Path file : listing.filter(path -> path.getFileName().toString().endsWith(".json")).toList()) {
                JsonNode pact = new com.fasterxml.jackson.databind.ObjectMapper().readTree(file.toFile());
                if (provider.equals(pact.path("provider").path("name").asText())) {
                    return pact;
                }
            }
        }
        throw new IOException("No pact for provider " + provider + " was found in " + pactDir);
    }

    private static String requestPath(JsonNode request) {
        JsonNode path = request.path("path");
        return path.isTextual() ? path.asText() : path.path("value").asText();
    }
}
