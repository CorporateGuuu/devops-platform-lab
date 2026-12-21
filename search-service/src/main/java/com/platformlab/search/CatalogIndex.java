package com.platformlab.search;

import co.elastic.clients.elasticsearch.ElasticsearchClient;
import co.elastic.clients.elasticsearch._types.Refresh;
import co.elastic.clients.elasticsearch._types.SortOrder;
import co.elastic.clients.elasticsearch.core.BulkRequest;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.util.HashSet;
import java.util.List;
import java.util.UUID;

@Service
class CatalogIndex {
    static final String ALIAS = "lab-products";
    private static final String PREFIX = "lab-products-v1-";
    private final ElasticsearchClient elastic;

    CatalogIndex(ElasticsearchClient elastic) {
        this.elastic = elastic;
    }

    record Results(long total, List<Product> products) {
    }

    Results search(String query, String type, int offset, int limit) throws IOException {
        var response = elastic.search(s -> s.index(ALIAS)
                .allowPartialSearchResults(false)
                .query(q -> q.bool(b -> {
                    b.must(m -> m.multiMatch(match -> match.query(query).fields("type^2", "description")));
                    if (type != null) {
                        b.filter(f -> f.term(t -> t.field("type.exact").value(type)));
                    }
                    return b;
                }))
                .sort(o -> o.score(score -> score.order(SortOrder.Desc)))
                .sort(o -> o.field(f -> f.field("type.exact").order(SortOrder.Asc)))
                .trackTotalHits(t -> t.enabled(true))
                .from(offset).size(limit), Product.class);
        if (response.timedOut()) {
            throw new IOException("Elasticsearch timed out");
        }
        var hits = response.hits();
        return new Results(hits.total().value(), hits.hits().stream().map(hit -> hit.source()).toList());
    }

    // Build a complete snapshot first. A partial bulk write must never replace a good catalog.
    void replace(List<Product> products) throws IOException {
        validate(products);
        String next = PREFIX + UUID.randomUUID();
        elastic.indices().create(i -> i.index(next)
                .settings(s -> s.numberOfShards("1").numberOfReplicas("0"))
                .mappings(m -> m
                        .properties("type", p -> p.text(t -> t.fields("exact", f -> f.keyword(k -> k))))
                        .properties("description", p -> p.text(t -> t))));

        var bulk = new BulkRequest.Builder().index(next).refresh(Refresh.WaitFor);
        for (var product : products) {
            bulk.operations(op -> op.index(i -> i.document(product)));
        }
        var result = elastic.bulk(bulk.build());
        if (result.errors() || result.items().size() != products.size()) {
            throw new IOException("Incomplete catalog bulk write to " + next);
        }

        // One cluster-state change. Keep previous snapshots available for inspection.
        var swap = elastic.indices().updateAliases(a -> a
                .actions(op -> op.remove(r -> r.index(PREFIX + "*").alias(ALIAS).mustExist(false)))
                .actions(op -> op.add(add -> add.index(next).alias(ALIAS))));
        if (!swap.acknowledged()) {
            throw new IOException("Unconfirmed catalog alias update for " + next);
        }
    }

    static void validate(List<Product> products) throws IOException {
        if (products == null || products.isEmpty()) {
            throw new IOException("Refusing to publish an empty catalog");
        }
        var types = new HashSet<String>();
        for (Product p : products) {
            if (p == null || p.type() == null || p.type().isBlank() || !types.add(p.type())
                    || p.description() == null || p.description().isBlank()) {
                throw new IOException("Invalid or duplicate catalog entry");
            }
        }
    }
}
