package com.framework.functional;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.framework.base.BaseApiTest;
import org.junit.jupiter.api.Test;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.Stream;

import static io.restassured.RestAssured.given;
import static io.restassured.module.jsv.JsonSchemaValidator.matchesJsonSchemaInClasspath;
import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.greaterThan;
import static org.hamcrest.Matchers.notNullValue;

class ProductsContractAndSchemaTest extends BaseApiTest {
    private static final ObjectMapper MAPPER = new ObjectMapper();

    @Test
    void productPageMatchesSchemaAndConsumerContract() throws IOException {
        String productsPath = text(environment().path("resources"), "products");

        given()
                .queryParam("limit", 5)
        .when()
                .get(productsPath)
        .then()
                .statusCode(200)
                .body(matchesJsonSchemaInClasspath("schemas/products-schema.json"))
                .body("products.size()", greaterThan(0))
                .body("products[0].id", notNullValue())
                .body("products[0].title", notNullValue())
                .body("total", greaterThan(0));

        JsonNode pact = readProductsPact();
        assertThat(pact.path("provider").path("name").asText()).isEqualTo("dummyjson-products");
        assertThat(pact.path("consumer").path("name").asText()).isEqualTo("polyglot-playwright-consumer");

        boolean describesProductList = false;
        for (JsonNode interaction : pact.path("interactions")) {
            JsonNode request = interaction.path("request");
            if ("GET".equalsIgnoreCase(request.path("method").asText()) && "/products".equals(requestPath(request))) {
                describesProductList = true;
                assertThat(interaction.path("response").path("status").asInt()).isEqualTo(200);
            }
        }
        assertThat(describesProductList)
                .as("consumer pact must describe GET /products")
                .isTrue();
    }

    @Test
    void singleProductExposesTheContractFields() {
        given()
        .when()
                .get("/products/{id}", 1)
        .then()
                .statusCode(200)
                .body("id", org.hamcrest.Matchers.equalTo(1))
                .body("title", notNullValue())
                .body("price", notNullValue());
    }

    private static JsonNode readProductsPact() throws IOException {
        Path pactDir = frameworkRoot().resolve("shared-data").resolve("pacts");
        assertThat(Files.isDirectory(pactDir)).as("shared-data/pacts exists").isTrue();
        List<Path> files = new ArrayList<>();
        try (Stream<Path> listing = Files.list(pactDir)) {
            listing.filter(path -> path.getFileName().toString().endsWith(".json")).forEach(files::add);
        }
        assertThat(files)
                .as("run the Playwright consumer suite to write a pact into shared-data/pacts")
                .isNotEmpty();
        for (Path file : files) {
            JsonNode pact = MAPPER.readTree(file.toFile());
            if ("dummyjson-products".equals(pact.path("provider").path("name").asText())) {
                return pact;
            }
        }
        throw new IOException("No pact for provider dummyjson-products was found in " + pactDir);
    }

    private static String requestPath(JsonNode request) {
        JsonNode path = request.path("path");
        if (path.isTextual()) {
            return path.asText();
        }
        return path.path("value").asText(path.toString());
    }
}
