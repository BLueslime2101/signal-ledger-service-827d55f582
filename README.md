# Signal Ledger Service

Reconcile duplicate events and compare service delivery across reporting periods. This independent portfolio application uses synthetic records.

## Run locally

Use Python 3.11 or later. All Python imports are local modules or standard library modules.

~~~sh
python checks.py
python service.py
~~~

Open http://127.0.0.1:8080 and select **Analyze and save**. Each observation needs its own ID. Repeated event keys are reconciled before computing period statistics.
The baseline metric is 4. Change the first record using {"event": "B"}
and run again. The expected metric is 2. Restore either run from history to inspect the difference.

## Container

~~~sh
docker build -t scenario-lab .
docker run --rm -p 127.0.0.1:8080:8080 -v scenario-data:/data scenario-lab
~~~

## Architecture and API

The dashboard sends a JSON array to POST /api/runs. The service validates every field against
scenario.json, computes a report in engine.py and saves input and result in one SQLite transaction.
Use a unique Idempotency-Key header for each new operation. Replaying the same key and input
returns the original run. A conflicting input returns 409.

~~~sh
curl -H "Content-Type: application/json" -H "Idempotency-Key: example-001" --data-binary @example.json http://127.0.0.1:8080/api/runs
~~~

GET /api/scenario provides the input contract. GET /api/runs returns the latest 20 runs with UTC timestamps.
GET /health is the process probe. Invalid input returns 400, oversized payloads 413 and unsupported media 415.

## Engineering decisions

**Why quarantine conflicting rows?** Choosing the first observation makes results depend on input order. Excluding an ambiguous key keeps the totals reproducible and makes exclusions visible.

The tests cover baseline and changed inputs, concurrent retries, persistence, invalid payloads, foreign origins and static paths.
CI runs the tests, checks the JavaScript, builds the Docker image and probes its health.

## Operating limits

Use synthetic data on a trusted computer. The API is single-user and has no account system.
Keep the port on loopback. Each run accepts up to 100 rows or 128 KiB. Back up the data directory
with the service stopped. For shared deployment add authentication, TLS, retention controls and a managed database.
