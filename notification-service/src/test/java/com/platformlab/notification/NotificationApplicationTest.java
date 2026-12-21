package com.platformlab.notification;

import com.fasterxml.jackson.databind.JsonMappingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThatThrownBy;

class NotificationApplicationTest {

    @Test
    void rejectsAnAssignmentWithoutASupplier() {
        var listener = new NotificationApplication(new ObjectMapper());
        assertThatThrownBy(() -> listener.notifyAssignment("""
                {"needId":"da758a1f-7f90-43b2-861f-1c153c2004ed"}
                """)).isInstanceOf(JsonMappingException.class)
                .hasRootCauseInstanceOf(IllegalArgumentException.class);
    }
}
