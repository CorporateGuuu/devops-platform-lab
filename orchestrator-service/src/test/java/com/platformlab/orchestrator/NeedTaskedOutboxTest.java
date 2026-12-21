package com.platformlab.orchestrator;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(properties = "orchestrator.kafka.enabled=true")
class NeedTaskedOutboxTest {

    @Test
    void onlyAssignmentsEnterTheOutboxAndRollbackRemovesThem(@Autowired TransactionTemplate tx,
            @Autowired NeedController controller, @Autowired JdbcTemplate jdbc) {
        String count = "select count(*) from need_tasked_outbox";
        tx.executeWithoutResult(transaction -> {
            controller.submit(new NeedController.NeedRequest("lab", "imagery", "north", 2));
            assertThat(jdbc.queryForObject(count, Integer.class)).isZero();
            controller.submit(new NeedController.NeedRequest("lab", "imagery", "east", 2));
            assertThat(jdbc.queryForObject(count, Integer.class)).isOne();
            transaction.setRollbackOnly();
        });
        assertThat(jdbc.queryForObject(count, Integer.class)).isZero();
    }
}
