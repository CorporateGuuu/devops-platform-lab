package com.platformlab.common;

import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class SupplierSelectorTest {

    private final Supplier alpha = new Supplier("alpha", Set.of("imagery"), Set.of("east"), 5, 0.90);
    private final Supplier bravo = new Supplier("bravo", Set.of("imagery", "report"), Set.of("east", "west"), 2, 0.97);
    private final Supplier charlie = new Supplier("charlie", Set.of("imagery"), Set.of("east"), 0, 0.99);

    @Test
    void picksMostReliableSupplierWithCapacity() {
        assertThat(SupplierSelector.select(List.of(alpha, bravo, charlie), "imagery", "east"))
                .contains(bravo);
    }

    @Test
    void skipsSuppliersWithNoCapacityEvenIfMostReliable() {
        assertThat(SupplierSelector.rank(List.of(alpha, bravo, charlie), "imagery", "east"))
                .containsExactly(bravo, alpha);
    }

    @Test
    void returnsEmptyWhenNobodyCoversTheRegion() {
        assertThat(SupplierSelector.select(List.of(alpha, charlie), "imagery", "west")).isEmpty();
    }

    @Test
    void breaksReliabilityTiesByCapacityThenName() {
        Supplier delta = new Supplier("delta", Set.of("report"), Set.of("west"), 9, 0.97);
        Supplier echo = new Supplier("echo", Set.of("report"), Set.of("west"), 9, 0.97);
        assertThat(SupplierSelector.rank(List.of(echo, bravo, delta), "report", "west"))
                .containsExactly(delta, echo, bravo);
    }

    @Test
    void rejectsInvalidSuppliers() {
        assertThatThrownBy(() -> new Supplier(" ", Set.of(), Set.of(), 1, 0.5))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new Supplier("x", Set.of(), Set.of(), -1, 0.5))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new Supplier("x", Set.of(), Set.of(), 1, 1.5))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
