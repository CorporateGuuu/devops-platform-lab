package com.platformlab.search;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.wait.strategy.Wait;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

import java.io.IOException;
import java.time.Duration;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@Testcontainers(disabledWithoutDocker = true)
class SearchElasticsearchTest {
    @Container
    static final GenericContainer<?> ES = new GenericContainer<>("elasticsearch:8.17.10")
            .withEnv("discovery.type", "single-node")
            .withEnv("xpack.security.enabled", "false")
            .withEnv("ingest.geoip.downloader.enabled", "false")
            .withEnv("node.store.allow_mmap", "false")
            .withEnv("ES_JAVA_OPTS", "-Xms512m -Xmx512m")
            .withExposedPorts(9200)
            .waitingFor(Wait.forHttp("/_cluster/health?wait_for_status=yellow&timeout=2s")
                    .withStartupTimeout(Duration.ofMinutes(3)));

    @DynamicPropertySource
    static void elasticsearch(DynamicPropertyRegistry registry) {
        registry.add("spring.elasticsearch.uris", () -> "http://" + ES.getHost() + ":" + ES.getMappedPort(9200));
    }

    @Autowired CatalogIndex index;
    @Autowired MockMvc mvc;

    @Test
    void searchesAnalyzedTextWithExactFilteringAndStablePages() throws Exception {
        index.replace(List.of(new Product("map", "Terrain data"), new Product("report", "Terrain data")));
        mvc.perform(get("/api/search?q=TERRAIN&offset=1&limit=1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.total").value(2))
                .andExpect(jsonPath("$.products.length()").value(1))
                .andExpect(jsonPath("$.products[0].type").value("report"));
        mvc.perform(get("/api/search?q=terrain&type=map"))
                .andExpect(jsonPath("$.total").value(1))
                .andExpect(jsonPath("$.products[0].description").value("Terrain data"));
        mvc.perform(get("/api/search?q=terrain&type=MAP")).andExpect(jsonPath("$.total").value(0));
    }

    @Test
    void switchesSnapshotsWithoutDuplicatesAndKeepsPreviousResultsOnBulkFailure() throws Exception {
        var original = new Product("map", "Old terrain");
        index.replace(List.of(original));
        // The exact keyword exceeds Lucene’s term limit, so only that bulk item fails.
        assertThatThrownBy(() -> index.replace(List.of(new Product("report", "New data"),
                new Product("x".repeat(33000), "New data"))))
                .isInstanceOf(IOException.class).hasMessageContaining("Incomplete catalog bulk write");
        assertThat(index.search("terrain", null, 0, 10).products()).containsExactly(original);
        assertThat(index.search("data", null, 0, 10).total()).isZero();

        var replacement = new Product("report", "Updated data");
        index.replace(List.of(replacement));
        index.replace(List.of(replacement));
        assertThat(index.search("terrain", null, 0, 10).total()).isZero();
        assertThat(index.search("updated", null, 0, 10).products()).containsExactly(replacement);
    }
}
