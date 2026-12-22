# System design debrief: real-time top-1,000 customer ranking

**Date:** 2026-12-22 · **Format:** 60-min system design, two interviewers, shared whiteboard · **Self-score:** 7/10

## The problem

A stream of card purchase events: `{event_id, customer_id, merchant_id, timestamp}`.
Build a **live ranking of the top 1,000 customers by number of purchases in the last 60 minutes** (sliding window), served over an **HTTP endpoint** to a downstream fraud-risk service (the fraud service itself is out of scope). Priorities: **high availability and low latency**.

## Final design

```
Card network ──► Kafka "card-purchases" (key = customer_id, 64+ partitions)
                    │
                    ▼
            Flink job (parallelism = partitions)
              1. keyBy(customer_id)
              2. dedupe: MapState<event_id> in RocksDB, TTL 1h
              3. 60 × 1-minute buckets per customer (ring buffer) + running total
              4. event-time timer per bucket → expire at minute + 60, total -= bucket
              5. emit (customer, total) on every change → local Top-1000 (min-heap + map)
                    │ every 1–5 s
                    ▼
            Global Top-N (parallelism 1) merges N × 1,000 → global Top-1,000
                    │ atomic write
                    ▼
            Redis: ranking:latest (JSON snapshot) + ranking:zset (sorted set, RENAME swap)
                    │
                    ▼
            Ranking API (stateless pods, in-memory cache 1–2 s)
              GET /v1/rankings/top
              GET /v1/rankings/customers/{id}
                    │
                    ▼
            Fraud service (out of scope)
```

### One event, end to end
`{e1, cust 123, merchant 456, 10:05:12}`
1. Kafka routes it by `customer_id` → partition 7 → Flink subtask that owns customer 123's keyed state.
2. Dedupe: `e1` not in `seen_ids` → add (TTL 1h). A duplicate is dropped here, **locally, no DB call**.
3. Truncate timestamp to the minute → bucket `10:05`. `buckets[10:05] += 1`, `total += 1` (3 → 4).
4. Register an event-time timer for `11:06`.
5. Emit `(123, 4)` → local Top-N.
6. Every 30 s Flink checkpoints RocksDB state **and** Kafka offsets together to S3 (async, processing never stops). Crash → restore + replay; dedupe prevents double counting.

### How the window slides
At `11:06` the timer fires, reads `buckets[10:05]` (say 2), `total = 87 − 2 = 85`, deletes the bucket, emits `(123, 85)`. The count goes down **even with no new purchase**. The minute buckets exist only in Flink state; Redis holds totals only.

### Why the global merge is exact
Each customer lives on exactly one partition, so any customer in the global top 1,000 must be in its own partition's top 1,000. The merge only touches `partitions × 1,000` rows.

### Per-event vs mini-batch
Default: every event does `+= 1` on keyed state (RocksDB memtable, local, microseconds). At extreme volume, enable mini-batch (~100 ms): sum in memory, write `+= N` once.

### Failure and lag
- **Consumer lag:** event time + watermarks → windows never expire early. Ranking stays correct, just stale. Expose `generated_at` + `window_end`; alert on consumer lag and snapshot age.
- **Late single event:** bounded out-of-orderness + allowed lateness. Still inside the window → count it. Older than the window → side output (dead-letter topic) + metric.
- **Redis down:** API serves its last in-memory snapshot with `stale: true` (never a 500 on the fraud path). Cold start loads from a compacted `ranking-snapshots` topic or S3. Optional `max_staleness` param lets the client reject data that's too old (→ 503, fraud service falls back to default rules).

### Latency targets
- Endpoint: **p50 ~1–2 ms, p99 < 10 ms** (served from memory; precomputed, nothing calculated per request).
- Freshness: **1–5 s** under normal load.

### Where I'd go deeper with more time
1. Hot keys / skew (bots) → load test, pre-aggregation, flagging.
2. State size and recovery time → incremental checkpoints, savepoint rescaling tests.
3. Late data correctness → watermark tuning + batch reconciliation job comparing live vs recomputed ranking.
4. Observability + chaos tests (kill a worker, kill Redis).

## Honest gaps (why 7, not 8+)

| Where | What happened | What to do next time |
|---|---|---|
| Opening | Accepted the problem without driving requirements and numbers first | First 5 min: ask ranking metric, window, events/sec, # customers, freshness, read QPS; do the capacity math out loud |
| Dedupe | First said it checks a database / the merger | Dedupe is **local keyed state with TTL**, because partitioning by `customer_id` sends duplicates to the same worker |
| Global ranking | Interviewer had to ask how per-customer counts become one ranking | Lead with the **two-stage Top-N** (local heap per partition → global merge) before being asked |
| Window expiry | Interviewer pointed out the minute granularity was missing from the drawing | Draw the **bucket state** next to the ranking from the start; explain timers proactively |
| Flink internals | Per-event vs batching only came up when asked | State the processing model up front: record-at-a-time, local RocksDB, async checkpoints |
| Delivery | Long answers, repeating the question back, filler | Answer in one sentence first, then detail. "Short answer: X. Here's why." |

## Path to 8/10 → 10/10
- **8:** Own the first 5 minutes (requirements + numbers), draw the whole pipeline once, walk one event end to end without prompting.
- **9:** Raise tradeoffs before being asked: exact vs approximate (Count-Min Sketch), freshness vs cost, availability vs consistency.
- **10:** Compare alternatives and justify the choice, e.g. *Redis-only* (`ZINCRBY` on per-minute keys + `ZUNIONSTORE` over 60 keys every second: simpler, but no dedupe/replay guarantees and heavy at scale) or *Kafka Streams* (no separate cluster, weaker windowing ops). Finish with failure modes and an SLO you'd commit to.

## Practice drills
1. Re-run this problem in 30 minutes, out loud, using the gaps table as a checklist.
2. Variants: rank by **amount spent**, by **distinct merchants per hour** (fraud signal), top-K **per merchant**.
3. Explain in 60 seconds each: watermarks, keyed state, checkpoint + offset exactly-once, two-stage Top-N.
