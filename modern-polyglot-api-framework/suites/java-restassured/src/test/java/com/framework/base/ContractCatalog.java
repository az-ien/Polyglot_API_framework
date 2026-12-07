package com.framework.base;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.fasterxml.jackson.dataformat.yaml.YAMLFactory;

import java.io.IOException;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Map;

/**
 * Reads the shared OpenAPI document and scenario file. Suites use this instead
 * of hardcoding an API.
 */
public final class ContractCatalog {
    private static final ObjectMapper YAML = new ObjectMapper(new YAMLFactory());
    private static final ObjectMapper JSON = new ObjectMapper();

    private final JsonNode spec;
    private final JsonNode scenarios;
    private final Map<String, Operation> operations;

    private ContractCatalog(JsonNode spec, JsonNode scenarios, Map<String, Operation> operations) {
        this.spec = spec;
        this.scenarios = scenarios;
        this.operations = operations;
    }

    public static ContractCatalog load() throws IOException {
        Path root = BaseApiTest.frameworkRoot();
        JsonNode spec = YAML.readTree(root.resolve("specs").resolve("openapi.yaml").toFile());
        JsonNode scenarios = YAML.readTree(root.resolve("specs").resolve("scenarios.yaml").toFile());
        Map<String, Operation> operations = new HashMap<>();
        Iterator<Map.Entry<String, JsonNode>> paths = spec.path("paths").fields();
        while (paths.hasNext()) {
            Map.Entry<String, JsonNode> path = paths.next();
            Iterator<Map.Entry<String, JsonNode>> methods = path.getValue().fields();
            while (methods.hasNext()) {
                Map.Entry<String, JsonNode> method = methods.next();
                JsonNode operation = method.getValue();
                if (!operation.path("operationId").isTextual()) {
                    continue;
                }
                operations.put(operation.path("operationId").asText(), new Operation(
                        operation.path("operationId").asText(),
                        method.getKey().toUpperCase(),
                        path.getKey()));
            }
        }
        return new ContractCatalog(spec, scenarios, operations);
    }

    public JsonNode scenarios() {
        return scenarios;
    }

    public Operation operation(String operationId) {
        Operation found = operations.get(operationId);
        if (found == null) {
            throw new IllegalArgumentException("OpenAPI operationId '" + operationId + "' was not found");
        }
        return found;
    }

    public String provider() {
        return scenarios.path("provider").asText();
    }

    public String consumer() {
        return scenarios.path("consumer").asText();
    }

    public JsonNode responseSchema(String operationId) {
        Operation target = operation(operationId);
        JsonNode operation = spec.path("paths").path(target.path()).path(target.method().toLowerCase());
        JsonNode responses = operation.path("responses");
        JsonNode success = responses.has("200") ? responses.path("200") : responses.path("201");
        JsonNode schema = success.path("content").path("application/json").path("schema");
        if (schema.isMissingNode() || schema.isNull()) {
            return null;
        }
        return sanitize(resolve(schema));
    }

    public String responseSchemaJson(String operationId) throws IOException {
        JsonNode schema = responseSchema(operationId);
        return schema == null ? null : JSON.writeValueAsString(schema);
    }

    public static Object substitute(JsonNode value, Map<String, Object> vars) {
        if (value == null || value.isNull() || value.isMissingNode()) {
            return null;
        }
        if (value.isTextual()) {
            String text = value.asText();
            if (text.matches("\\{\\{\\s*[\\w.]+\\s*}}")) {
                return vars.get(text.replace("{", "").replace("}", "").trim());
            }
            return text;
        }
        if (value.isObject()) {
            Map<String, Object> copy = new HashMap<>();
            value.fields().forEachRemaining(entry -> copy.put(entry.getKey(), substitute(entry.getValue(), vars)));
            return copy;
        }
        if (value.isArray()) {
            return JSON.convertValue(value, java.util.List.class);
        }
        if (value.isNumber()) {
            return value.numberValue();
        }
        if (value.isBoolean()) {
            return value.booleanValue();
        }
        return value.asText();
    }

    public static Object readPath(Object body, String expression) {
        Object current = body;
        String[] parts = expression.replaceAll("\\[(\\d+)]", ".$1").split("\\.");
        for (String part : parts) {
            if (part.isEmpty()) {
                continue;
            }
            if (current instanceof java.util.List<?> list) {
                current = list.get(Integer.parseInt(part));
            } else if (current instanceof Map<?, ?> map) {
                current = map.get(part);
            } else {
                throw new IllegalStateException("Cannot read '" + expression + "' from the response");
            }
        }
        return current;
    }

    public static String applyPath(String template, Map<String, Object> pathParams) {
        String resolved = template;
        for (Map.Entry<String, Object> entry : pathParams.entrySet()) {
            resolved = resolved.replace("{" + entry.getKey() + "}", String.valueOf(entry.getValue()));
        }
        return resolved;
    }

    private JsonNode resolve(JsonNode node) {
        java.util.Set<String> seen = new java.util.HashSet<>();
        JsonNode current = node;
        while (current.has("$ref")) {
            String ref = current.path("$ref").asText();
            if (!seen.add(ref) || !ref.startsWith("#/")) {
                break;
            }
            current = spec;
            for (String part : ref.substring(2).split("/")) {
                current = current.path(part);
            }
        }
        if (current.isObject()) {
            ObjectNode copy = current.deepCopy();
            copy.remove("$ref");
            Iterator<Map.Entry<String, JsonNode>> fields = copy.fields();
            while (fields.hasNext()) {
                Map.Entry<String, JsonNode> field = fields.next();
                copy.set(field.getKey(), resolve(field.getValue()));
            }
            return copy;
        }
        if (current.isArray()) {
            ArrayNode copy = JSON.createArrayNode();
            current.forEach(item -> copy.add(resolve(item)));
            return copy;
        }
        return current;
    }

    private JsonNode sanitize(JsonNode node) {
        if (node.isObject()) {
            ObjectNode copy = ((ObjectNode) node).deepCopy();
            copy.remove(java.util.List.of("example", "xml", "format", "enum", "nullable", "discriminator"));
            if (copy.path("type").asText().equals("object") && !copy.has("additionalProperties")) {
                copy.put("additionalProperties", true);
            }
            Iterator<Map.Entry<String, JsonNode>> fields = copy.fields();
            while (fields.hasNext()) {
                Map.Entry<String, JsonNode> field = fields.next();
                copy.set(field.getKey(), sanitize(field.getValue()));
            }
            return copy;
        }
        if (node.isArray()) {
            ArrayNode copy = JSON.createArrayNode();
            node.forEach(item -> copy.add(sanitize(item)));
            return copy;
        }
        return node;
    }

    public record Operation(String operationId, String method, String path) {
    }
}
