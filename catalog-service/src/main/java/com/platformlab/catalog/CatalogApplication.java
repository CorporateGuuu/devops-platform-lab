package com.platformlab.catalog;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@SpringBootApplication
@EnableConfigurationProperties(CatalogApplication.CatalogProperties.class)
public class CatalogApplication {

    public static void main(String[] args) {
        SpringApplication.run(CatalogApplication.class, args);
    }

    /** Product catalog is config-driven so each environment can differ without a rebuild. */
    @ConfigurationProperties(prefix = "catalog")
    public record CatalogProperties(List<Product> products) {
        public CatalogProperties {
            products = products == null ? List.of() : List.copyOf(products);
        }
    }

    public record Product(String type, String description) {
    }

    @RestController
    @RequestMapping("/api/products")
    static class ProductController {

        private final CatalogProperties catalog;

        ProductController(CatalogProperties catalog) {
            this.catalog = catalog;
        }

        @GetMapping
        List<Product> list() {
            return catalog.products();
        }

        @GetMapping("/{type}")
        ResponseEntity<Product> get(@PathVariable String type) {
            return catalog.products().stream()
                    .filter(p -> p.type().equals(type))
                    .findFirst()
                    .map(ResponseEntity::ok)
                    .orElse(ResponseEntity.notFound().build());
        }
    }
}
