# Moving a search workload from Kinetica to Elasticsearch

**Design note for the practice lab.** This repository runs Elasticsearch. It has no Kinetica connection, production data, migration job or benchmark. The example below assumes a team wants to move product discovery while keeping its analytics available.

## Decide what moves

Start with the questions users ask. Kinetica supports SQL analytics, including GPU-accelerated spatial and time-series work. Elasticsearch retrieves and ranks documents. A product description search is a useful candidate. A query joining tracks to sensor observations over a moving time window needs separate evidence before moving.

| Existing requirement | Candidate design | Check before cutover |
|---|---|---|
| Look up an exact product code | Map a stable identifier as a keyword | Case, leading zeros, uniqueness and missing IDs |
| Find descriptions containing an idea | Analyze text and rank matches, with examples reviewed by users | Compare the top results against relevance judgments |
| Filter points by time and area | Consider a date and geo_point field | Verify time zones, longitude/latitude order, boundary cases and precision |
| Large joins, spatial SQL or complex aggregations | Keep these in Kinetica initially, or materialize an agreed read model upstream | Compare results, freshness, query plans, latency and operating cost |

Only the product text and type filter are implemented here. The lab calls the catalog API and rebuilds a small snapshot. It assumes one row per type. That assumption would lose data if several source records shared a type.

## Rehearse the move

1. **Inventory the source.** Record the SQL, tables, joins, data owners, row-level access rules, retention, acceptable lag and latency targets. Choose a stable source key and a consistent snapshot boundary. Resolve how updates and deletes will be captured before starting the export.
2. **Design the document.** Agree on the fields that belong together and the join rules needed to produce one document per source key. Use explicit mappings and a versioned index. Carry the source key as the document ID for repeatable incremental writes. Preserve access restrictions in the serving layer and test them with different roles.
3. **Backfill and catch up.** Export an authorized snapshot in bounded batches. Inspect each bulk result, record failed keys and retry safely. Replay changes after the boundary in order, including deletions. If there is no reliable change feed, arrange a write pause and a final reconciliation with the source owner.
4. **Compare both paths.** Run representative queries side by side. Compare distinct keys, missing or extra records, exact filters, deleted records, authorization, freshness and p95 latency under the same load. For ranked queries, agree on useful top results with users. SQL row order and search scores have different meanings.
5. **Cut over gradually.** Keep Kinetica current. Route a small share of search traffic to the new endpoint and monitor error rate, latency, empty results and lag. Increase traffic only after the agreed checks pass.
6. **Rehearse rollback.** Route traffic back to the original Kinetica query path if quality or service targets fail. An Elasticsearch alias can switch between Elasticsearch indices only. It cannot redirect traffic to Kinetica. Keep the old path available through the rollback window and get owner approval before retirement.

If a team later moves analytics in the other direction, start from authoritative records, rebuild the relational and spatial model in Kinetica, and compare the same business queries. An analyzed search index alone may omit fields needed to reconstruct the source.
