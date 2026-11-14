package io.github.aditya388182.secfin.integration;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;

import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;
import tools.jackson.databind.SerializationFeature;
import tools.jackson.databind.json.JsonMapper;

/**
 * Writes the OpenAPI document to target/openapi.json (pretty, keys sorted). `make contract` copies it to
 * api/openapi.json and regenerates the Angular types; CI fails on any diff.
 */
@SpringBootTest
@AutoConfigureMockMvc
@Testcontainers
class OpenApiExportTest {

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer(
            DockerImageName.parse(ApiIntegrationTest.IMAGE).asCompatibleSubstituteFor("postgres"));

    @Autowired MockMvc mvc;

    @Test
    void exportOpenApi() throws Exception {
        String body = mvc.perform(get("/api/v1/openapi.json")).andReturn().getResponse().getContentAsString();
        JsonMapper mapper = JsonMapper.builder()
                .enable(SerializationFeature.INDENT_OUTPUT)
                .enable(SerializationFeature.ORDER_MAP_ENTRIES_BY_KEYS)
                .build();
        Object tree = mapper.readValue(body, Object.class);
        Path out = Path.of("target", "openapi.json");
        Files.writeString(out, mapper.writeValueAsString(tree) + "\n");
        assertThat(Files.size(out)).isPositive();
    }
}
