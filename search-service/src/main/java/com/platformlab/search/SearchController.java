package com.platformlab.search;

import co.elastic.clients.elasticsearch._types.ElasticsearchException;
import io.github.resilience4j.circuitbreaker.CallNotPermittedException;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestClientException;

import java.io.IOException;

@RestController
@RequestMapping("/api/search")
class SearchController {
    private static final Logger log = LoggerFactory.getLogger(SearchController.class);
    private final CatalogIndex index;
    private final CatalogClient catalog;

    SearchController(CatalogIndex index, CatalogClient catalog) {
        this.index = index;
        this.catalog = catalog;
    }

    @GetMapping
    CatalogIndex.Results search(@RequestParam @NotBlank @Size(max = 200) String q,
                                @RequestParam(required = false) @Size(min = 1, max = 50) String type,
                                @RequestParam(defaultValue = "0") @Min(0) @Max(9950) int offset,
                                @RequestParam(defaultValue = "10") @Min(1) @Max(50) int limit) throws IOException {
        return index.search(q.strip(), type, offset, limit);
    }

    record Indexed(int indexed) {
    }

    // One writer in this local lab. Reads remain available while it rebuilds.
    @PostMapping("/reindex")
    synchronized Indexed reindex() throws IOException {
        var products = catalog.fetch();
        index.replace(products);
        return new Indexed(products.size());
    }

    @ExceptionHandler(CallNotPermittedException.class)
    ProblemDetail paused() {
        return ProblemDetail.forStatusAndDetail(HttpStatus.SERVICE_UNAVAILABLE,
                "Catalog circuit open. Refresh paused until the next probe.");
    }

    @ExceptionHandler({IOException.class, ElasticsearchException.class, RestClientException.class})
    ProblemDetail unavailable(Exception failure) {
        log.warn("Catalog search or rebuild failed", failure);
        return ProblemDetail.forStatusAndDetail(HttpStatus.SERVICE_UNAVAILABLE,
                "Check Elasticsearch, the catalog service and the lab-products alias.");
    }
}
