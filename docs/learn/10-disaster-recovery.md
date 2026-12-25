# Disaster recovery and business continuity

Think of a repair shop with a notebook of every order. If its laptop breaks,
a spare laptop and a copy of the software are useful, but the shop still needs
the notebook. A nightly copy may save yesterday's orders and miss today's.
**Recovery point objective (RPO)** is how much time of data loss the business
can tolerate. **Recovery time objective (RTO)** is how long the service may
be unavailable. Neither is a measured result until you rehearse recovery.

In a large program, platform, database, application and security teams agree
which records are authoritative, where protected backups live, who can recover
them, and how to verify the restored business service. A passing backup job,
a healthy pod, and a working application are different checks.

## Follow the drill

1. `compose.dr.yaml` defines separate source and recovery PostgreSQL 16
   databases, two orchestrator containers, and a catalog/Elasticsearch/search
   stack. Docker Compose uses a generated project name and dynamic loopback
   ports. Kafka is disabled; no external notifications are sent.
2. `recovery_lab/__main__.py` submits a synthetic need to the source API.
   The orchestrator commits it to PostgreSQL with Flyway's schema. The
   backup command runs `pg_dump --format=custom` and publishes a private
   directory containing `platformlab.dump` and `manifest.json` only after
   the dump succeeds. The manifest includes size, SHA-256, and start/end
   epoch timestamps. A second need is committed after the backup.
3. The source API and database stop. The tool checks both the digest and
   archive size, refuses a running recovery API or a nonempty destination,
   and streams the archive to `pg_restore --single-transaction --exit-on-error`
   on **recovered-db**. It never drops the source or cleans an existing DB.
   The recovery API starts against that database. It must return the first
   exact record, return 404 for the second, and persist a new submission.
4. A separate incident stops search and deletes only the uniquely named
   project's disposable Elasticsearch container and its anonymous data
   volume. The replacement must have no `lab-products` alias. Search rebuilds
   from `GET /api/products`; the drill checks the count, alias and actual
   query/filter results.
5. `report.json` records the conservative backup-age bound, database
   recovery time through verified read/write, search recovery time through
   verified queries, and the known lost record count. The drill fails if
   any check or objective fails and removes its own Compose stack. The
   backup and report survive outside Docker.
6. Separately, `scripts/test-gitops.sh` creates a disposable kind cluster
   and verifies Argo CD repairs scale drift and recreates a deleted catalog
   Deployment. The UID must change, the rollout must become healthy and
   synced, and the Python health check must pass within the lab's 240s
   target. This is a stateless workload recovery, not a whole-cluster restore.

## Run it

Use JDK 21, Maven 3.9+, Python 3.12, Docker Compose v2 and sufficient memory
for Elasticsearch and the JVMs. Work at the repo root. Use a new evidence
directory every time.

```bash
mvn -B -ntp verify
python -m unittest discover -s recovery_lab/tests -v
python -m recovery_lab drill --output recovery-evidence/drill-01
cat recovery-evidence/drill-01/report.json
python -m recovery_lab verify recovery-evidence/drill-01/backup
```

The proposed **lab targets**, not production service commitments, are:
120 seconds for the backup-age RPO bound, 180 seconds for PostgreSQL/API
recovery and 240 seconds for search reconstruction. They are adjustable via
`--max-rpo`, `--max-rto` and `--max-search-rto`. The RPO measure is the
elapsed wall-clock time from dump start to simulated loss, a conservative
bound for this quiescent snapshot scenario, not an exact WAL position.
RTO uses a monotonic timer beginning before the simulated stop and ending
after verification; the original build and initial image pull occur before
the incident. One post-backup write is knowingly lost in the recovered
copy. A different production workload can have different timing and loss.

The dedicated GitHub Actions job runs the offline guardrail tests, builds
the required services, executes the disposable drill and uploads only the
JSON report, not the database archive. The existing Maven and GitOps jobs
continue to exercise the rest of the platform.

## Automate a backup and rehearse an operator restore

Use only the explicit lab file and a unique `platform-dr-` project name.
In a separate terminal from other exercises:

```bash
project=platform-dr-manual
docker compose -p "$project" -f compose.dr.yaml up -d --build source-api
docker compose -p "$project" -f compose.dr.yaml logs source-api
python -m recovery_lab backup --project "$project" recovery-evidence/manual-01
python -m recovery_lab verify recovery-evidence/manual-01
docker compose -p "$project" -f compose.dr.yaml up -d --wait recovered-db
python -m recovery_lab restore --project "$project" recovery-evidence/manual-01
docker compose -p "$project" -f compose.dr.yaml up -d --build recovered-api
docker compose -p "$project" -f compose.dr.yaml port recovered-api 8080
# When done, remove only this lab stack:
docker compose -p "$project" -f compose.dr.yaml down -v
```

Wait for source startup and schema migration before the backup. The backup
subcommand can be invoked by a scheduler with a new timestamped output
directory each time, a restrictive umask, failure alerting and a reviewed
retention policy. No recurring production backup job is installed by this
lab. A local backup is not a disaster-proof copy: store approved backups
separately and protect access. The checksum detects accidental modification;
it is not a signature against an attacker who controls both files.

## What breaks and how to notice

| Signal | What to check |
|---|---|
| Dump failed, no final directory | Check source PostgreSQL readiness, disk space and credentials; rerun to a new directory. |
| Size/hash mismatch | Quarantine the copy. Do not restore it. Obtain an intact backup. |
| Recovery database not empty | Stop the recovery API and use a new empty destination. Never overwrite the source. |
| API readiness but wrong record | Compare the recovered assignment and timestamps; readiness alone is not sufficient. |
| Missing Elasticsearch alias | Ensure the authoritative catalog is healthy, then reindex and verify query results and counts. |
| Deployment never returns | Check Argo CD sync/health, repository access, image availability and namespace policy in the disposable kind cluster. |
| Objective exceeded | Record the failed target; assess backup frequency, recovery dependencies and elapsed time. |

## Production boundaries

Logical dumps do not provide point-in-time recovery. A real PostgreSQL plan
may use WAL archiving, managed snapshots or replica failover, with tested
backup retention, encryption, authentication, cross-account or offline
copies, monitoring and access controls. This exercise has no such production
infrastructure. GitOps recovers desired configuration, not Secrets or volume
contents; a real cluster rebuild also needs networking, credentials, images
and persistent-data recovery. Kafka is intentionally off: restoring an old
outbox against a live broker can replay already-delivered events, so reconcile
offsets, deduplicate effects, and design safe replay before a real cutover.
The catalog is a small static source; no Elasticsearch production snapshot
or analytics migration is performed. Do not use this drill on live data.

## Say it in an interview

“In my practice lab I separated the source of truth from a derived search
index. I verified a logical backup, restored it to a fresh database and
proved exactly which record survived and that new writes worked. I measured
recovery against explicit targets and deliberately demonstrated a write
outside the backup's recovery point. I rebuilt the lost search index and
tested a deleted stateless Kubernetes Deployment returning through GitOps.
For production I'd agree RPO/RTO with the business, test isolated encrypted
backups and point-in-time recovery, and rehearse dependency and event
reconciliation before declaring recovery complete.”
