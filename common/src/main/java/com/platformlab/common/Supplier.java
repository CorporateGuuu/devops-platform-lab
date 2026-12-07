package com.platformlab.common;

import java.util.Set;

/**
 * A source that can fulfil requests for certain product types in certain regions.
 *
 * @param name         unique supplier name
 * @param productTypes product types this supplier can produce
 * @param regions      regions this supplier covers
 * @param capacity     open task slots right now (0 = full)
 * @param reliability  historical on-time rate, 0.0 to 1.0
 */
public record Supplier(String name, Set<String> productTypes, Set<String> regions,
                       int capacity, double reliability) {

    public Supplier {
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("supplier name is required");
        }
        if (capacity < 0) {
            throw new IllegalArgumentException("capacity cannot be negative");
        }
        if (reliability < 0.0 || reliability > 1.0) {
            throw new IllegalArgumentException("reliability must be between 0 and 1");
        }
        productTypes = Set.copyOf(productTypes);
        regions = Set.copyOf(regions);
    }

    public boolean canFulfil(String productType, String region) {
        return capacity > 0 && productTypes.contains(productType) && regions.contains(region);
    }
}
