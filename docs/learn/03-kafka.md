# 03 · Kafka and the assignment that arrived late

Fitzgerald, try this in the practice lab. Stop the notification service, submit a need and start the service again. How does it know what happened while it was away?

## Think of a dispatch book

A dispatcher writes each assignment on a numbered line. The radio team and the billing team each keep a bookmark. When the radio team goes home, dispatch keeps writing. The next shift picks up at its bookmark. Billing can be pages ahead.

Kafka keeps that book on a server called a **broker**. A **producer** writes events to a named stream called a **topic**. Each topic has one or more ordered sections called **partitions**. Each **consumer group** keeps its own bookmark (a committed **offset**) per partition. Reading a record leaves it available for other groups until Kafka's retention policy removes it.

## Why a big program would use it

Imagine five teams need to know about a new assignment. Calling five APIs during checkout makes a slow team everyone’s problem. With Kafka, each team can read the same event at its own pace, deploy independently and replay retained records after fixing a bug. Replicas in one group divide partitions between them. A second team needs a different group to receive its own copy.

The trade-off is time. An HTTP 201 confirms the assignment. The notification can arrive later. Teams also have to agree on field names, monitor backlogs and handle duplicates.

## Follow one request

From the repository root, use Java 21, Maven 3.9+ and Docker Compose v2. Run each service in a separate terminal.

```bash
mvn -B -ntp verify
docker compose up -d --wait kafka

# Terminal A
java -jar notification-service/target/notification-service.jar

# Terminal B
ORCHESTRATOR_KAFKA_ENABLED=true java -jar orchestrator-service/target/orchestrator-service.jar --server.port=18080

# Terminal C, once the web service starts
curl -fsS localhost:18080/api/needs -H 'Content-Type: application/json' \
  -d '{"requester":"lab","productType":"imagery","region":"east","priority":2}'
```

Find the returned ID in terminal A beside `assigned to bravo`. That log entry is the lab notification. It sends no email or SMS. Try `north` in place of `east` with curl's `-i` flag instead of `-f`. Expect 422 and no assignment event.

1. In `orchestrator-service/src/main/java/com/platformlab/orchestrator/NeedController.java`, the controller selects a supplier and saves the need. Only a successful match raises a local event.
2. The shared record in `common/src/main/java/com/platformlab/common/NeedTasked.java` carries just `needId` and `supplier`. The requester stays in the database.
3. With Kafka enabled, `NeedTaskedOutbox.java` beside the controller adds a pending row in the **same transaction**. Both writes commit together or both roll back. Flyway creates the table from `orchestrator-service/src/main/resources/db/migration/V2__need_tasked_outbox.sql`.
4. A scheduled worker locks one available row, sends JSON to `need-tasked.v1` keyed by need ID and deletes the row after Kafka acknowledges it. A failed send leaves work for another attempt. PostgreSQL keeps pending rows across app restarts. The default in-memory database loses them on exit.
5. In `notification-service/src/main/java/com/platformlab/notification/NotificationApplication.java`, the listener reads the JSON and logs the assignment. Its group, `notifications`, commits progress after processing each record. See `notification-service/src/main/resources/application.yml`.

The single broker in `docker-compose.yml` uses the image's local defaults, including automatic topic creation and plaintext on localhost:9092. For a different broker, set `SPRING_KAFKA_BOOTSTRAP_SERVERS` on both Java processes. The orchestrator defaults to Kafka off. Requests made with it off are never queued for later publication.

## What breaks and how to notice

| Symptom | First check |
|---|---|
| Requests succeed but no events reach Kafka | Check the enable flag and broker address. Look for producer timeouts. In PostgreSQL, run `SELECT count(*) FROM need_tasked_outbox` to see pending sends. |
| Events reach Kafka but notifications fall behind | Check the group's lag and active members using [drill 12](../LAB-EXERCISES.md#drill-12-catch-up-after-a-consumer-outage). |
| One ID appears twice | A crash after Kafka accepts the event but before the outbox delete commits can cause a resend. A consumer can also restart before committing its offset. A real delivery system should deduplicate by assignment ID. |
| A record repeatedly fails | Check the consumer logs for a JSON error and compare the fields with the shared record. Spring Kafka can skip a bad record after retries. This lab has no dead-letter topic. |

This is a small local exercise. The worker handles one row per poll, and the broker has no replica to take over if it fails. Stop the Java processes with Ctrl+C and run `docker compose down` when finished. Treat the local broker data as disposable.

## Say it in an interview

“In my practice lab I used Kafka to let a notification worker catch up after downtime. The API saves an assignment and its pending event together. A background worker publishes the event and waits for Kafka’s acknowledgement. I can stop the consumer, watch lag grow, then restart it and match the logged ID to the HTTP response. I’d plan for duplicate delivery before connecting it to anything that sends a real message.”
