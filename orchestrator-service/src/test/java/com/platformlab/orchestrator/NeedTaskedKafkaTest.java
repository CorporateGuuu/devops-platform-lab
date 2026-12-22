package com.platformlab.orchestrator;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platformlab.common.NeedTasked;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;

import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = "orchestrator.kafka.enabled=true")
@AutoConfigureMockMvc
@ActiveProfiles("postgres")
@DirtiesContext
@Testcontainers(disabledWithoutDocker = true)
class NeedTaskedKafkaTest {

    @Container
    static final KafkaContainer BROKER = new KafkaContainer("apache/kafka:3.9.1");

    @Container
    @ServiceConnection
    static final PostgreSQLContainer<?> DATABASE = new PostgreSQLContainer<>("postgres:16-alpine");

    @DynamicPropertySource
    static void kafka(DynamicPropertyRegistry registry) {
        registry.add("spring.kafka.bootstrap-servers", BROKER::getBootstrapServers);
    }

    @Test
    void publishesCommittedAssignmentWithNeedIdAsKey(@Autowired MockMvc mvc, @Autowired ObjectMapper json,
                                                     @Autowired JdbcTemplate jdbc) throws Exception {
        var result = mvc.perform(post("/api/needs").contentType(MediaType.APPLICATION_JSON).content("""
                {"requester":"lab","productType":"imagery","region":"east","priority":2}
                """)).andExpect(status().isCreated()).andReturn();
        String id = json.readTree(result.getResponse().getContentAsString()).get("id").asText();

        try (var consumer = new KafkaConsumer<>(Map.of("bootstrap.servers", BROKER.getBootstrapServers(),
                "group.id", "verify", "auto.offset.reset", "earliest"),
                new StringDeserializer(), new StringDeserializer())) {
            consumer.subscribe(List.of(NeedTasked.TOPIC));
            var records = consumer.poll(Duration.ofSeconds(30));
            assertThat(records.count()).isEqualTo(1);
            var record = records.iterator().next();
            assertThat(record.key()).isEqualTo(id);
            assertThat(json.readValue(record.value(), NeedTasked.class))
                    .isEqualTo(new NeedTasked(UUID.fromString(id), "bravo"));
        }
        await().untilAsserted(() -> assertThat(jdbc.queryForObject(
                "select count(*) from need_tasked_outbox", Integer.class)).isZero());
    }
}
