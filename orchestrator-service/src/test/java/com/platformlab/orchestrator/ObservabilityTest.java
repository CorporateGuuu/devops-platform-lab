package com.platformlab.orchestrator;

import io.micrometer.tracing.Span;
import io.micrometer.tracing.Tracer;
import io.micrometer.tracing.otel.bridge.OtelTracer;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.actuate.observability.AutoConfigureObservability;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.containsString;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * Checks what Prometheus and the tracing backend will actually see.
 * Spring Boot switches metrics export and tracing off in tests by default;
 * {@code @AutoConfigureObservability} turns them back on so we test the real wiring.
 */
@SpringBootTest
@AutoConfigureMockMvc
@AutoConfigureObservability
class ObservabilityTest {

    @Autowired
    private MockMvc mvc;

    @Autowired
    private Tracer tracer;

    @Test
    void prometheusEndpointExposesHttpHistogramAndBusinessCounter() throws Exception {
        mvc.perform(post("/api/needs").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"requester\":\"obs\",\"productType\":\"imagery\",\"region\":\"east\",\"priority\":1}"))
                .andExpect(status().isCreated());
        mvc.perform(post("/api/needs").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"requester\":\"obs\",\"productType\":\"imagery\",\"region\":\"north\",\"priority\":1}"))
                .andExpect(status().isUnprocessableEntity());

        mvc.perform(get("/actuator/prometheus"))
                .andExpect(status().isOk())
                // Histogram buckets are what the p95 alert and dashboard panel are computed from.
                .andExpect(content().string(containsString("http_server_requests_seconds_bucket{")))
                .andExpect(content().string(containsString("application=\"orchestrator-service\"")))
                .andExpect(content().string(containsString(
                        "needs_submitted_total{application=\"orchestrator-service\",outcome=\"tasked\",supplier=\"bravo\"} 1.0")))
                .andExpect(content().string(containsString(
                        "needs_submitted_total{application=\"orchestrator-service\",outcome=\"unfulfillable\",supplier=\"none\"} 1.0")));
    }

    @Test
    void tracerIsOpenTelemetryAndProducesW3cTraceIds() {
        assertThat(tracer).isInstanceOf(OtelTracer.class);
        Span span = tracer.nextSpan().name("test").start();
        try {
            // W3C Trace Context: 32 hex chars for the trace, 16 for the span. These are the IDs
            // that show up in log lines and in the traceparent header sent to other services.
            assertThat(span.context().traceId()).matches("[0-9a-f]{32}");
            assertThat(span.context().spanId()).matches("[0-9a-f]{16}");
        } finally {
            span.end();
        }
    }
}
