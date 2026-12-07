package com.platformlab.orchestrator;

import com.platformlab.common.NeedStatus;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.Instant;
import java.util.UUID;

/** A submitted need as stored in the {@code needs} table (schema: db/migration/V1__create_needs.sql). */
@Entity
@Table(name = "needs")
class NeedEntity {

    @Id
    private UUID id;

    @Column(nullable = false, length = 100)
    private String requester;

    @Column(name = "product_type", nullable = false, length = 50)
    private String productType;

    @Column(nullable = false, length = 50)
    private String region;

    @Column(nullable = false)
    private int priority;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private NeedStatus status;

    @Column(length = 100)
    private String supplier;

    @Column(name = "submitted_at", nullable = false)
    private Instant submittedAt;

    protected NeedEntity() {
        // for JPA
    }

    NeedEntity(UUID id, String requester, String productType, String region, int priority,
               NeedStatus status, String supplier, Instant submittedAt) {
        this.id = id;
        this.requester = requester;
        this.productType = productType;
        this.region = region;
        this.priority = priority;
        this.status = status;
        this.supplier = supplier;
        this.submittedAt = submittedAt;
    }

    UUID getId() {
        return id;
    }

    String getRequester() {
        return requester;
    }

    String getProductType() {
        return productType;
    }

    String getRegion() {
        return region;
    }

    int getPriority() {
        return priority;
    }

    NeedStatus getStatus() {
        return status;
    }

    String getSupplier() {
        return supplier;
    }

    Instant getSubmittedAt() {
        return submittedAt;
    }
}
