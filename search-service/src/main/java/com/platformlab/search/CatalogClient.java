package com.platformlab.search;

import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.circuitbreaker.CircuitBreakerConfig;
import io.github.resilience4j.retry.Retry;
import io.github.resilience4j.retry.RetryConfig;
import io.micrometer.core.instrument.MeterRegistry;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.HttpServerErrorException;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

import java.net.http.HttpClient;
import java.time.Duration;
import java.util.List;

@Component
class CatalogClient {
    private static final Logger log = LoggerFactory.getLogger(CatalogClient.class);
    private final RestClient http;
    private final CircuitBreaker breaker;
    private final Retry retry;

    CatalogClient(RestClient.Builder builder, MeterRegistry meters, @Value("${catalog.url}") String url,
                  @Value("${catalog.open-duration:10s}") Duration openDuration) {
        var client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(1)).build();
        var factory = new JdkClientHttpRequestFactory(client);
        factory.setReadTimeout(Duration.ofSeconds(2));
        http = builder.baseUrl(url).requestFactory(factory).build();

        retry = Retry.of("catalog", RetryConfig.custom()
                .maxAttempts(2).waitDuration(Duration.ofMillis(100))
                .retryExceptions(ResourceAccessException.class, HttpServerErrorException.class)
                .build());
        breaker = CircuitBreaker.of("catalog", CircuitBreakerConfig.custom()
                .slidingWindowSize(3).minimumNumberOfCalls(3).failureRateThreshold(100)
                .ignoreExceptions(HttpClientErrorException.class)
                .waitDurationInOpenState(openDuration).permittedNumberOfCallsInHalfOpenState(1)
                .build());

        var retries = meters.counter("catalog.fetch.retries");
        var rejected = meters.counter("catalog.fetch.rejected");
        retry.getEventPublisher().onRetry(event -> retries.increment());
        breaker.getEventPublisher()
                .onCallNotPermitted(event -> rejected.increment())
                .onStateTransition(event -> log.info("Catalog circuit {}", event.getStateTransition()));
    }

    List<Product> fetch() {
        // Count one outcome per logical fetch, including any retry. Writes stay outside both policies.
        return breaker.executeSupplier(() -> retry.executeSupplier(() ->
                http.get().uri("/api/products").retrieve().body(new ParameterizedTypeReference<>() {})));
    }
}
