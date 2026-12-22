package com.platformlab.notification;

import com.platformlab.common.NeedTasked;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;

import java.time.Duration;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

@SpringBootTest
@DirtiesContext
@Testcontainers(disabledWithoutDocker = true)
@ExtendWith(OutputCaptureExtension.class)
class NotificationKafkaTest {

    @Container
    static final KafkaContainer BROKER = new KafkaContainer("apache/kafka:3.9.1");

    @DynamicPropertySource
    static void kafka(DynamicPropertyRegistry registry) {
        registry.add("spring.kafka.bootstrap-servers", BROKER::getBootstrapServers);
    }

    @Test
    void logsConsumedAssignment(@Autowired KafkaTemplate<String, String> producer, CapturedOutput output) {
        String id = UUID.randomUUID().toString();
        producer.send(NeedTasked.TOPIC, id, """
                {"needId":"%s","supplier":"charlie"}
                """.formatted(id)).join();
        await().atMost(Duration.ofSeconds(30)).untilAsserted(() ->
                assertThat(output.getOut()).contains("Need " + id + " assigned to charlie"));
    }
}
