package com.platformlab.orchestrator;

import com.platformlab.common.NeedStatus;
import com.platformlab.common.Supplier;
import com.platformlab.common.SupplierSelector;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

/**
 * The "checkout" step: a user submits a need, the back end validates it,
 * picks the best supplier, tasks it, and reports status back.
 * Needs are stored through {@link NeedRepository}: PostgreSQL with the
 * {@code postgres} profile, in-memory H2 with the default {@code memory} profile.
 */
@RestController
@RequestMapping("/api/needs")
class NeedController {

    private final SupplierProperties registry;
    private final NeedRepository needs;

    NeedController(SupplierProperties registry, NeedRepository needs) {
        this.registry = registry;
        this.needs = needs;
    }

    // Size limits match the column lengths in V1__create_needs.sql.
    record NeedRequest(@NotBlank @Size(max = 100) String requester,
                       @NotBlank @Size(max = 50) String productType,
                       @NotBlank @Size(max = 50) String region,
                       @Min(1) @Max(5) int priority) {
    }

    record Need(String id, String requester, String productType, String region, int priority,
                NeedStatus status, String supplier, Instant submittedAt) {

        static Need from(NeedEntity e) {
            return new Need(e.getId().toString(), e.getRequester(), e.getProductType(), e.getRegion(),
                    e.getPriority(), e.getStatus(), e.getSupplier(), e.getSubmittedAt());
        }
    }

    @PostMapping
    @Transactional
    ResponseEntity<Need> submit(@Valid @RequestBody NeedRequest request) {
        Optional<Supplier> supplier =
                SupplierSelector.select(registry.suppliers(), request.productType(), request.region());

        NeedEntity saved = needs.save(new NeedEntity(
                UUID.randomUUID(),
                request.requester(),
                request.productType(),
                request.region(),
                request.priority(),
                supplier.isPresent() ? NeedStatus.TASKED : NeedStatus.UNFULFILLABLE,
                supplier.map(Supplier::name).orElse(null),
                // Microsecond precision: what PostgreSQL's timestamptz stores, so reads match writes.
                Instant.now().truncatedTo(ChronoUnit.MICROS)));

        // 201 when tasked; 422 tells the caller the request was valid but nobody can fill it.
        HttpStatus status = supplier.isPresent() ? HttpStatus.CREATED : HttpStatus.UNPROCESSABLE_ENTITY;
        return ResponseEntity.status(status).body(Need.from(saved));
    }

    /** All needs, newest first; or, with both {@code region} and {@code status}, just that slice. */
    @GetMapping
    @Transactional(readOnly = true)
    ResponseEntity<List<Need>> list(@RequestParam(required = false) String region,
                                    @RequestParam(required = false) NeedStatus status) {
        if ((region == null) != (status == null)) {
            return ResponseEntity.badRequest().build();
        }
        List<NeedEntity> rows = region == null
                ? needs.findAllByOrderBySubmittedAtDesc()
                : needs.findByRegionAndStatusOrderBySubmittedAtDesc(region, status);
        return ResponseEntity.ok(rows.stream().map(Need::from).toList());
    }

    @GetMapping("/{id}")
    @Transactional(readOnly = true)
    ResponseEntity<Need> get(@PathVariable String id) {
        return parseId(id)
                .flatMap(needs::findById)
                .map(Need::from)
                .map(ResponseEntity::ok)
                .orElse(ResponseEntity.notFound().build());
    }

    private static Optional<UUID> parseId(String id) {
        try {
            return Optional.of(UUID.fromString(id));
        } catch (IllegalArgumentException notAUuid) {
            return Optional.empty();
        }
    }
}
