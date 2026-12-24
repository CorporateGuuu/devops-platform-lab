# 06 · Angular 18 and the Atlas request portal

Fitzgerald, try to answer a simple question from the browser. If you ask for imagery in the east, which supplier gets the work? Now ask for a map in the north. The portal records both requests, even though only the first one gets a supplier.

## Think of a service desk

An analyst walks up to a desk. A clerk shows the catalog, looks up a description, takes a request and hands back a receipt. Different departments own each decision. The clerk brings their answers together in one conversation.

Angular runs that desk in the browser. A **component** holds the current screen state. Its **template** describes what to show for that state. A **service** handles communication with the backend. The Java orchestrator still chooses the supplier. Changing the screen cannot change that business rule.

## Why large programs use this approach

Teams can release the user interface separately from the APIs as long as they agree on URLs, fields and response codes. TypeScript catches mistakes inside the client at build time. A real browser test is still important because it crosses the network boundary, exercises the proxy and sees what the server actually sends.

The trade-off is that several services can fail independently. A search outage should leave the catalog usable. A timed-out submission can be more complicated because the server might already have saved it.

## Run the local exercise

From the repository root use Java 21, Maven 3.9+, Node.js 22, npm, Docker Compose v2, Bash, curl and jq. The commands below use the Linux/macOS Compose file separator. Start with the lab ports free. The Compose stack supplies all three HTTP services.

```bash
mvn -B -ntp verify
npm --prefix frontend ci
npm --prefix frontend run build
export COMPOSE_FILE=compose.search.yaml:compose.frontend.yaml
docker compose up -d --build
scripts/check-search.sh
curl -fsS --retry 30 --retry-all-errors --retry-delay 1 localhost:4200/ready/orchestrator
```

Open `http://localhost:4200`. The smoke script creates the Elasticsearch snapshot used by the search box. The blank search box reads directly from the catalog.

1. Search for **overhead**. You should see Imagery. Choose **Request**, enter a practice ID, select East and submit. The receipt should say **Tasked · bravo**.
2. Clear the search and request Map in North. The receipt explains why there is no supplier. Open **Requests**, filter by **Unfulfillable** and open the row to find the request ID.
3. Choose **Service status** to check API readiness. This checks the processes. It cannot tell you how fresh the search index is.

Run `npm --prefix frontend test` against this running stack with Google Chrome installed. To use another Chromium executable, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` to its absolute path. The tests submit real practice requests. Use a disposable instance.

For live editing, keep the services up and run `npm --prefix frontend start -- --port 4210` in another terminal. Use port 4210 for the development server. To refresh the packaged portal after changes, repeat the Angular build and run `docker compose up -d --build portal`.

When finished, stop the development server and run `docker compose down -v` in the shell where you exported `COMPOSE_FILE`, then `unset COMPOSE_FILE`. This removes the lab containers and their disposable volumes. The orchestrator uses in-memory H2 by default, so its requests disappear on restart.

## Trace one request

| Step | File | What happens |
|---|---|---|
| Start | `frontend/src/main.ts` | Angular starts the standalone component and makes HttpClient available. |
| Browse | `frontend/src/app.component.html` | The template turns each returned product into a card. |
| Search | `frontend/src/app.component.ts` | After a short typing pause, RxJS switchMap replaces an older lookup with the latest one. Clearing the box restores the catalog. |
| Submit | `frontend/src/api.ts` | The browser posts requester, product type, region and priority to `/api/needs`. It never selects the supplier. |
| Route | `frontend/nginx.conf` and `compose.frontend.yaml` | NGINX serves the built files and forwards relative API paths to containers. The browser uses one origin. The development server uses `frontend/proxy.json` instead. |
| Decide | `orchestrator-service/src/main/java/com/platformlab/orchestrator/NeedController.java` | A successful assignment returns 201. A saved request with no matching supplier returns 422 and an ID. |
| Verify | `frontend/tests/portal.spec.ts` | Playwright checks real search results, the returned ID after reload, the mobile filter and readiness. |

## What breaks and how to notice

| Symptom | Check |
|---|---|
| Products appear but search fails | Check the search service and index. Try [the outage drill](../LAB-EXERCISES.md#angular-drill-search-goes-offline). |
| The browser shows 502 while direct API calls work | Inspect `docker compose logs portal` and the destination in `frontend/nginx.conf`. Inside a container, localhost refers to that container. |
| Network tools show 422 | Inspect the response body. An ID with `UNFULFILLABLE` means the request was saved. |
| Submit times out | Refresh Requests and look for the submitted request before retrying. The API has no idempotency key. |

This local practice stack has no login or user isolation. Everyone sees the same history. Use sample IDs only. Angular 18 is the milestone version and is past its supported lifetime. Upgrade before a production deployment.

## Say it in an interview

“In my practice lab I built an Angular portal over three Spring Boot APIs. I used relative URLs and an NGINX proxy so the browser has one origin. I handled a saved but unfulfillable request separately from a network failure, and I tested that behavior in Chromium against the running services. I also stopped search and checked that someone could still browse the catalog.”
