package com.platformlab.search;

import com.sun.net.httpserver.HttpServer;
import io.github.resilience4j.circuitbreaker.CallNotPermittedException;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.HttpServerErrorException;
import org.springframework.web.client.RestClient;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.awaitility.Awaitility.await;

class CatalogClientTest {
    private final AtomicInteger calls = new AtomicInteger();
    private final SimpleMeterRegistry meters = new SimpleMeterRegistry();
    private volatile int failures;
    private int failureStatus = 503;
    private HttpServer server;
    private CatalogClient catalog;

    @BeforeEach
    void start() throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/api/products", exchange -> {
            try (exchange) {
                if (calls.incrementAndGet() <= failures) {
                    exchange.sendResponseHeaders(failureStatus, -1);
                    return;
                }
                byte[] data = """
                        [{"type":"map","description":"Terrain"}]
                        """.getBytes(StandardCharsets.UTF_8);
                exchange.getResponseHeaders().set("Content-Type", "application/json");
                exchange.sendResponseHeaders(200, data.length);
                exchange.getResponseBody().write(data);
            }
        });
        server.start();
        catalog = new CatalogClient(RestClient.builder(), meters,
                "http://127.0.0.1:" + server.getAddress().getPort(), Duration.ofSeconds(1));
    }

    @AfterEach
    void stop() {
        server.stop(0);
        meters.close();
    }

    @Test
    void transientFailureRecoversWithinOneFetch() {
        failures = 1;
        assertThat(catalog.fetch()).containsExactly(new Product("map", "Terrain"));
        assertThat(calls).hasValue(2);
        assertThat(meters.get("catalog.fetch.retries").counter().count()).isEqualTo(1);
    }

    @Test
    void clientErrorsAreNeitherRetriedNorCountedAsOutages() {
        failureStatus = 400;
        failures = 4;
        for (int i = 0; i < failures; i++) {
            assertThatThrownBy(catalog::fetch).isInstanceOf(HttpClientErrorException.class);
        }
        assertThat(calls).hasValue(4);
        assertThat(meters.get("catalog.fetch.retries").counter().count()).isZero();
    }

    @Test
    void failedProbeReopensCircuitAndSuccessfulProbeRestoresTraffic() {
        failures = 8;
        for (int i = 0; i < 3; i++) {
            assertThatThrownBy(catalog::fetch).isInstanceOf(HttpServerErrorException.class);
        }
        assertThatThrownBy(catalog::fetch).isInstanceOf(CallNotPermittedException.class);
        assertThat(calls).hasValue(6);
        assertThat(meters.get("catalog.fetch.rejected").counter().count()).isEqualTo(1);

        await().atMost(Duration.ofSeconds(5)).untilAsserted(() ->
                assertThatThrownBy(catalog::fetch).isInstanceOf(HttpServerErrorException.class));
        assertThatThrownBy(catalog::fetch).isInstanceOf(CallNotPermittedException.class);
        assertThat(calls).hasValue(8);

        await().atMost(Duration.ofSeconds(5)).ignoreException(CallNotPermittedException.class)
                .until(() -> catalog.fetch().size() == 1);
        assertThat(catalog.fetch()).containsExactly(new Product("map", "Terrain"));
        assertThat(calls).hasValue(10);
    }
}
