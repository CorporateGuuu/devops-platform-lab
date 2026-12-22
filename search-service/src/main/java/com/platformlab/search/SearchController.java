package com.platformlab.search;

import co.elastic.clients.elasticsearch._types.ElasticsearchException;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.io.IOException;
import java.net.http.HttpClient;
import java.time.Duration;
import java.util.List;

@RestController
@RequestMapping("/api/search")
class SearchController {
    private static final Logger log = LoggerFactory.getLogger(SearchController.class);
    private final CatalogIndex index;
    private final RestClient catalog;

    SearchController(CatalogIndex index, RestClient.Builder builder, @Value("${catalog.url}") String url) {
        this.index = index;
        var client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();
        var factory = new JdkClientHttpRequestFactory(client);
        factory.setReadTimeout(Duration.ofSeconds(10));
        this.catalog = builder.baseUrl(url).requestFactory(factory).build();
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
        List<Product> products = catalog.get().uri("/api/products").retrieve()
                .body(new ParameterizedTypeReference<>() {});
        index.replace(products);
        return new Indexed(products.size());
    }

    @ExceptionHandler({IOException.class, ElasticsearchException.class, RestClientException.class})
    ProblemDetail unavailable(Exception failure) {
        log.warn("Catalog search or rebuild failed", failure);
        return ProblemDetail.forStatusAndDetail(HttpStatus.SERVICE_UNAVAILABLE,
                "Check Elasticsearch, the catalog service and the lab-products alias.");
    }
}
