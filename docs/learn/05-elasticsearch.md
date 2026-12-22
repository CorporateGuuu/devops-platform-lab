# 05 · Elasticsearch and catalog search

Fitzgerald, suppose you remember seeing the word “overhead” in a product description, but you don’t know which product to request. The catalog has an endpoint that looks up a product by its exact type. How do you get from the word you remember to the type you need?

## Think of the index at the back of a book

Look up “overhead” in the index and you get a page number. You can turn straight to the page. Elasticsearch builds something similar called an **inverted index**. It splits text into searchable terms and records which documents contain them. Here, a document is a product with a type and a description.

The catalog owns the original descriptions. Elasticsearch holds a searchable copy. When the book changes, the index needs updating too.

## Why big programs use it

A large catalog might combine descriptions from several teams. People remember words, spellings vary and some matches are more useful than others. A search engine can rank matches and narrow them with filters while the application that owns the records continues serving normal requests.

That extra copy costs storage and can become stale. For the three products in this lab, scanning a list would work. This exercise lets you practice the operational problems before the dataset gets large.

## Try it locally

Use Java 21, Maven 3.9+, Docker Compose v2, Bash, curl and jq. Start in the repo root. The Dockerfile expects packaged jars.

```bash
mvn -B -ntp verify
docker compose -f compose.search.yaml up -d --build
scripts/check-search.sh
curl -fsS 'localhost:18082/api/search?q=overhead' | jq
```

The script waits for both Java services, loads the catalog twice and checks that a result appears once. The query should return this response.

```json
{
  "total": 1,
  "products": [
    {"type": "imagery", "description": "Overhead imagery of an area of interest"}
  ]
}
```

Try a few variations.

```bash
curl -fsS 'localhost:18082/api/search?q=OVERHEAD&type=imagery' | jq
curl -fsS 'localhost:18082/api/search?q=overhead&type=report' | jq
curl -fsS 'localhost:18082/api/search?q=map%20report&offset=0&limit=1' | jq
```

The first query still finds imagery. The second has zero matches because the type filter is exact and case-sensitive. The last matches either word and returns one page. `total` counts all matches before pagination. Try offset 1 for the next result. Queries allow 1–200 characters, a page holds 1–50 products and the offset ranges from 0 to 9,950.

## Follow a request through the repo

1. **Read the source.** `catalog-service/src/main/resources/application.yml` lists the products. `CatalogApplication.java` exposes them at `GET /api/products` on host port 18081.
2. **Build the copy.** `POST /api/search/reindex` in `search-service/src/main/java/com/platformlab/search/SearchController.java` fetches that list. The controller calls `CatalogIndex.java` in the same directory. Empty catalogs, duplicate types and missing descriptions fail validation.
3. **Make it searchable.** Each rebuild creates a new index named `lab-products-v1-<uuid>`. The mapping stores `description` and `type` as analyzed text. It also stores `type.exact` as a keyword, preserving the full value for filtering and sorting.
4. **Switch readers.** The service sends a bulk request, waits for the documents to become visible and checks the result for individual failures. It then moves the stable name `lab-products` to the new index in one alias update. A failed bulk write leaves the old index serving queries.
5. **Find a match.** `GET /api/search` searches the alias using the Elasticsearch Java client. A type match gets extra weight. Results sort by relevance, then exact type to break ties. The service returns the matching products without making another catalog call.

This is a manual snapshot. After changing the catalog, rebuild its jar and container, then run `curl -fsS -X POST localhost:18082/api/search/reindex`. There is no automatic change feed.

## What breaks and how to notice

| Symptom | First check |
|---|---|
| HTTP 400 | Look for a blank query, an oversized page or a negative offset. |
| HTTP 503 before the first load | Check `curl -fsS localhost:9200/_cat/aliases/lab-products`. The alias exists only after a successful rebuild. |
| Search works but new descriptions are missing | Compare `localhost:18081/api/products` with search results. Check the last rebuild and the active alias. |
| Rebuild fails but queries still work | See [the catalog outage drill](../LAB-EXERCISES.md#search-drill-keep-reading-during-a-catalog-outage). A successful HTTP bulk response can still contain failed items. |
| Both operations fail | Check `docker compose -f compose.search.yaml ps`, Elasticsearch logs and `curl -fsS localhost:9200/_cluster/health`. App readiness alone cannot prove the index exists. |

## Lab boundaries and cleanup

`compose.search.yaml` binds host ports to loopback. Elasticsearch security is disabled for this single-node exercise. Keep the stack local. The rebuild endpoint is unauthenticated, assumes one writer and loads the whole catalog in memory. A shared deployment would need authenticated access, protected transport, coordinated writers, bounded batches and an index retention policy.

Old and incomplete indices remain on disk for inspection. List them with `curl -fsS 'localhost:9200/_cat/indices/lab-products-*?v'`. When finished, remove the disposable stack and its local volumes with `docker compose -f compose.search.yaml down -v`.

## Where Kinetica fits

A ranked description search and a spatial SQL join answer different questions. The [Kinetica migration note](../KINETICA-MIGRATION.md) walks through choosing workloads, validating a backfill and keeping a rollback path. The lab does not run Kinetica.

## Say it in an interview

“In my practice lab I built a Spring Boot search service over the product catalog. I used analyzed text for words people remember and a keyword for exact product types. I load a fresh index, check every bulk result and move an alias only after the data is searchable. I tested a partial write failure against real Elasticsearch and checked that the previous results stayed available. The trade-off is freshness, because this version refreshes on demand.”
