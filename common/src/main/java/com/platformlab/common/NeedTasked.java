package com.platformlab.common;

import java.util.UUID;

/** Public event contract. Keep requester details out of the shared topic. */
public record NeedTasked(UUID needId, String supplier) {
    public static final String TOPIC = "need-tasked.v1";

    public NeedTasked {
        if (needId == null || supplier == null || supplier.isBlank()) {
            throw new IllegalArgumentException("An assignment requires a need ID and supplier");
        }
    }
}
