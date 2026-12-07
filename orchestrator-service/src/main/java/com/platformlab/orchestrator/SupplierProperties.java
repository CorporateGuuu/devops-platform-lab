package com.platformlab.orchestrator;

import com.platformlab.common.Supplier;
import org.springframework.boot.context.properties.ConfigurationProperties;

import java.util.List;

/**
 * Supplier registry loaded from configuration (application.yml locally,
 * a ConfigMap in Kubernetes), so suppliers change without a rebuild.
 */
@ConfigurationProperties(prefix = "orchestrator")
public record SupplierProperties(List<Supplier> suppliers) {

    public SupplierProperties {
        suppliers = suppliers == null ? List.of() : List.copyOf(suppliers);
    }
}
