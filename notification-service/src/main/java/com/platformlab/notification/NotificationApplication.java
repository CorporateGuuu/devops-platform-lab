package com.platformlab.notification;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.platformlab.common.NeedTasked;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.kafka.annotation.KafkaListener;

@SpringBootApplication
public class NotificationApplication {

    private static final Logger log = LoggerFactory.getLogger(NotificationApplication.class);
    private final ObjectMapper json;

    public NotificationApplication(ObjectMapper json) {
        this.json = json;
    }

    public static void main(String[] args) {
        SpringApplication.run(NotificationApplication.class, args);
    }

    @KafkaListener(topics = NeedTasked.TOPIC)
    public void notifyAssignment(String message) throws JsonProcessingException {
        NeedTasked event = json.readValue(message, NeedTasked.class);
        log.info("Need {} assigned to {}", event.needId(), event.supplier());
    }
}
