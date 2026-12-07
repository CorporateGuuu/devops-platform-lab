package com.platformlab.common;

import java.util.Comparator;
import java.util.List;
import java.util.Optional;

/**
 * Picks the best supplier for a request: it must cover the product type and region
 * and have open capacity; among those, the most reliable wins, then the one with
 * the most free capacity, then alphabetical order so the result is deterministic.
 */
public final class SupplierSelector {

    private static final Comparator<Supplier> BEST_FIRST =
            Comparator.comparingDouble(Supplier::reliability).reversed()
                    .thenComparing(Comparator.comparingInt(Supplier::capacity).reversed())
                    .thenComparing(Supplier::name);

    private SupplierSelector() {
    }

    public static Optional<Supplier> select(List<Supplier> suppliers, String productType, String region) {
        return suppliers.stream()
                .filter(s -> s.canFulfil(productType, region))
                .min(BEST_FIRST);
    }

    /** Ranked list of every supplier that could take the request, best first. */
    public static List<Supplier> rank(List<Supplier> suppliers, String productType, String region) {
        return suppliers.stream()
                .filter(s -> s.canFulfil(productType, region))
                .sorted(BEST_FIRST)
                .toList();
    }
}
