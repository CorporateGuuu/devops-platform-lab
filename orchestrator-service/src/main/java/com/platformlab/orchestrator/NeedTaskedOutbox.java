package com.platformlab.orchestrator;

import com.platformlab.common.NeedTasked;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.event.EventListener;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.util.UUID;

@Component
@ConditionalOnProperty(name = "orchestrator.kafka.enabled", havingValue = "true")
@EnableScheduling
class NeedTaskedOutbox {

    private final JdbcTemplate jdbc;
    private final KafkaTemplate<String, NeedTasked> kafka;

    NeedTaskedOutbox(JdbcTemplate jdbc, KafkaTemplate<String, NeedTasked> kafka) {
        this.jdbc = jdbc;
        this.kafka = kafka;
    }

    // Synchronous listener joins the controller's transaction, including rollback.
    @EventListener
    @Transactional(propagation = Propagation.MANDATORY)
    public void enqueue(NeedTasked event) {
        jdbc.update("insert into need_tasked_outbox (need_id, supplier) values (?, ?)",
                event.needId(), event.supplier());
    }

    @Scheduled(fixedDelay = 250)
    @Transactional
    public void publishNext() {
        // Claim one committed row. Other replicas can handle the remaining rows.
        var pending = jdbc.query("""
                select need_id, supplier from need_tasked_outbox
                order by sequence_id limit 1 for update skip locked
                """, (rs, row) -> new NeedTasked(rs.getObject("need_id", UUID.class), rs.getString("supplier")));
        if (pending.isEmpty()) {
            return;
        }
        var event = pending.getFirst();
        // Wait for acknowledgement before deleting. A failed send leaves the row for retry.
        kafka.send(NeedTasked.TOPIC, event.needId().toString(), event).join();
        jdbc.update("delete from need_tasked_outbox where need_id = ?", event.needId());
    }
}
