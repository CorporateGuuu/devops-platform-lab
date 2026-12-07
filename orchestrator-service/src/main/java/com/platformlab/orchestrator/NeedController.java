package com.platformlab.orchestrator;

import com.platformlab.common.NeedStatus;
import com.platformlab.common.Supplier;
import com.platformlab.common.SupplierSelector;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.Instant;
import java.util.Collection;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

/**
 * The "checkout" step: a user submits a need, the back end validates it,
 * picks the best supplier, tasks it, and reports status back.
 */
@RestController
@RequestMapping("/api/needs")
class NeedController {

    private final SupplierProperties registry;
    private final Map<String, Need> needs = new ConcurrentHashMap<>();

    NeedController(SupplierProperties registry) {
        this.registry = registry;
    }

    record NeedRequest(@NotBlank String requester,
                       @NotBlank String productType,
                       @NotBlank String region,
                       @Min(1) @Max(5) int priority) {
    }

    record Need(String id, String requester, String productType, String region, int priority,
                NeedStatus status, String supplier, Instant submittedAt) {
    }

    @PostMapping
    ResponseEntity<Need> submit(@Valid @RequestBody NeedRequest request) {
        Optional<Supplier> supplier =
                SupplierSelector.select(registry.suppliers(), request.productType(), request.region());

        Need need = new Need(
                UUID.randomUUID().toString(),
                request.requester(),
                request.productType(),
                request.region(),
                request.priority(),
                supplier.isPresent() ? NeedStatus.TASKED : NeedStatus.UNFULFILLABLE,
                supplier.map(Supplier::name).orElse(null),
                Instant.now());
        needs.put(need.id(), need);

        // 201 when tasked; 422 tells the caller the request was valid but nobody can fill it.
        HttpStatus status = supplier.isPresent() ? HttpStatus.CREATED : HttpStatus.UNPROCESSABLE_ENTITY;
        return ResponseEntity.status(status).body(need);
    }

    @GetMapping
    Collection<Need> list() {
        return needs.values();
    }

    @GetMapping("/{id}")
    ResponseEntity<Need> get(@PathVariable String id) {
        return Optional.ofNullable(needs.get(id))
                .map(ResponseEntity::ok)
                .orElse(ResponseEntity.notFound().build());
    }
}
