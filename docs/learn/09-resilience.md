# Resilience when the catalog goes offline

Picture a librarian who prints a list of books each morning. If the publisher stops answering the phone, readers can still use yesterday’s list. Calling once more might get through. Redialing all morning ties up the librarian. A **retry** is the extra call. A **circuit breaker** sets a point to stop calling and try again later.

On a big program, several services may depend on the same catalog. If every caller retries repeatedly, a struggling service has to handle extra work just as it tries to recover. Timeouts limit waiting, a small retry budget allows for a temporary failure, and an open circuit rejects new work quickly. Keeping a previous snapshot is useful only when the business can tolerate stale answers.

## Follow a request

The Java files below live in `search-service/src/main/java/com/platformlab/search/`.

1. `POST /api/search/reindex` reaches `SearchController.java`. One refresh runs at a time in this process. `CatalogClient.java` asks Resilience4j for permission to fetch `GET /api/products`.
2. **Closed** means requests pass through. The HTTP client has a one-second connection timeout and a two-second read timeout. On a transport error or HTTP 5xx it waits 100 ms and tries once more. HTTP 4xx responses get no retry and are ignored by the breaker.
3. The breaker counts the final outcome of each fetch. If all three most recent counted fetches failed, it **opens**. Further refreshes return HTTP 503 with “Catalog circuit open” without contacting the catalog. The ten-second default can be changed with `catalog.open-duration`.
4. After that wait, the next refresh triggers **half-open**. One logical fetch gets through. Success closes the circuit. Another server failure after retry opens it again. There is no timer that refreshes data on its own.
5. After a successful fetch, `CatalogIndex.java` validates the products, builds an index and switches the `lab-products` alias. These writes sit outside the retry. A failed write can leave a closed catalog circuit and a failed refresh.
6. `GET /api/search?q=overhead` goes straight to Elasticsearch. The old snapshot stays searchable during catalog downtime if it was published beforehand and Elasticsearch is healthy.

## Run the drill

Use JDK 21, Maven 3.9+, Docker Compose v2, Bash, curl, jq and k6 (CI pins v1.0.0). Run from the repo root. This stops and starts the local catalog container and creates new indices. Use a disposable stack with the default ten-second cooldown. Keep ports 9200, 18081 and 18082 free.

```bash
mvn -B -ntp verify
docker compose -f compose.search.yaml up -d --build
scripts/check-resilience.sh
docker compose -f compose.search.yaml logs search | grep 'Catalog circuit'
```

The script first runs `scripts/check-search.sh` to build and verify a baseline. It stops the catalog, checks four failed refreshes, verifies the open-circuit response and checks that the alias stayed put. Then it restarts the catalog, waits for readiness and requests a refresh. Only an explicit circuit rejection is safe to repeat here. The script checks that the alias changed.

`load/search.js` runs against loopback in three separate phases, before, during and after the outage. Each phase uses three virtual users for five seconds with a 200 ms pause between reads. Each must complete at least 30 requests, have no HTTP failures, pass every status and product check, and keep p95 below one second. That means at least 95% of measured request durations should be under a second. A threshold failure exits nonzero and fails CI. This small exercise cannot establish production capacity or guarantee uninterrupted availability between phases.

For a second drill without Docker, run the failed-probe test. It uses a local HTTP server and a shorter wait. It counts actual requests to verify the open circuit sends none.

```bash
mvn -B -ntp -pl search-service -Dtest=CatalogClientTest test
```

## What breaks and how to notice

| Signal | What to check |
|---|---|
| Refresh 503 while search works | Inspect the response detail and the search logs. Check catalog readiness. Compare the alias before and after a successful refresh. |
| Catalog is back but refresh is still rejected | Allow the cooldown to pass and trigger one refresh. Look for the half-open transition. Each replica has its own breaker. |
| Search fails too | Check Elasticsearch health and whether a first snapshot was published. There is no second search backend. |
| k6 returns a failure | Look for the failed threshold. A 200 with the wrong product fails the content check. A high p95 with correct products calls for checking CPU, memory and Elasticsearch latency. |

Inspect cumulative retry and rejection counters with `curl -fsS localhost:18082/actuator/prometheus | grep '^catalog_fetch_'`. Compare changes across a run. A retry is an extra attempt while a rejection saves a call.

To remove the disposable stack and its data, run `docker compose -f compose.search.yaml down -v`.

## Say it in an interview

“In my practice lab I used Resilience4j to bound catalog retries and pause refreshes after repeated failures. I stopped the catalog and used k6 to check both the product and response time from the previous snapshot. I proved recovery by watching a probe close the circuit and checking the alias moved to a new index. I’d agree on a freshness limit with the product owner before using that approach for time-sensitive data.”
