# Optional Better Stack reporting

Fork for Linux (unofficial) can send wrapper errors and command analytics to
Better Stack. Reporting is **off by default**, requires explicit configuration,
and is always disabled by `--offline`. No additional Python dependency is needed.

## Configure

Create a Better Stack Logs source and a separate Python Errors application,
correlating the application with the source when it is created. Copy their
HTTPS ingestion URL and Errors DSN from Better Stack, then configure:

```sh
fork-linux config set telemetry.errors_dsn 'YOUR_ERRORS_DSN'
fork-linux config set telemetry.logs_url 'YOUR_LOGS_HTTPS_URL'
fork-linux config set telemetry.enabled true
```

Supply the Logs source token through `FORK_LINUX_TELEMETRY_LOGS_TOKEN` in the
launch environment. It is intentionally not a config key: `config list` and
`config get` must not print it. Never put a team API token in the application,
repository or release package. End users may use their own Better Stack account.
An empty or invalid Errors DSN or Logs URL disables only that destination.
Source checkouts use `environment=development`; packages use `production`.
Real-Fork/Wine test tiers suppress reporting even if opt-in is inherited.

```sh
fork-linux telemetry status --json
fork-linux telemetry test --json
fork-linux config set telemetry.enabled false
```

The explicit test sends a synthetic error and a successful command event to
configured destinations under `environment=telemetry-test`. Exit 0 means the
HTTP endpoints accepted all attempted deliveries, **not** that indexing finished.
Exit 17 means delivery was disabled, incomplete or failed. Check both destinations
in Better Stack before relying on them. Status never prints credentials.

## Collected fields and limits

Errors include the wrapper release, package flavor, command name, numeric exit
code, exception class and at most 32 wrapper stack frames (module, function and
line). Exception messages become a fixed safe description. Frames contain no
absolute filenames, source text or local variables. Routine user outcomes such as
cancellation, bad arguments, lock contention and a running Fork are not error issues.

Analytics include `schema_version=1`, service, UTC timestamp, release, package
flavor, environment, command, exit code and numeric `duration_ms`. There are no
persistent installation identifiers or user identifiers, so these events cannot
measure unique users or retention. `command.completed` is a wrapper command's
outcome. `launch.prepared` is emitted just before exec into Wine: it does **not**
prove that Fork opened a window, ran successfully or later exited normally.

Never uploaded: repository names or contents, paths, command arguments, URLs,
credentials, environment dumps, raw logs, source context, exception messages,
Fork settings, account files, or proprietary Fork binaries. Better Stack receives
the sender's network address as part of normal HTTPS delivery.

At most two analytics events (launch preparation and an outcome if exec fails)
and one error are attempted per invocation. Configuration and telemetry commands
do not generate production events. Both destinations use
HTTPS on validated Better Stack ingestion hosts, certificate verification and
no redirects. No retries or durable queue are used: outages, quota/rate limits,
process termination and slow networking can lose events. The socket timeout is
one second; foreground flushing has a shared 1.2-second deadline (150 ms before
launch). Delivery threads are daemons, so DNS cannot keep the command alive.
These limits bound each invocation, not account-wide costs. Set account spending
limits and monitor ingestion usage in Better Stack.

This wrapper cannot observe exceptions inside the official Fork executable or
Wine after exec. The official application stays unmodified.

## Maintainer verification and operational lessons

The project destinations are Logs source **3006565** and Errors application
**3006566**, in the European region, team **657889**. Credentials stay in the
operator's environment, not this document or release artifacts.

- [Reporting dashboard](https://telemetry.betterstack.com/team/t657889/dashboards/1259632)
- [Logs source](https://telemetry.betterstack.com/team/t657889/sources/3006565)
- [Errors application](https://errors.betterstack.com/team/t657889/applications/3006566)

Reused lessons from RoRadio's `RoRadio/Core/Analytics.cs` and Whisper Pro ASR's
[PR #85](https://github.com/ventura8/Whisper-Pro-ASR/pull/85), specifically
`modules/monitoring/error_reporting.py`, `modules/core/betterstack_logs.py` and
`modules/monitoring/handled.py`: separate Errors from routine Logs, separate
credentials, retain numeric timings, bound repeat reporting and shutdown, and
verify each destination independently. Neither project's dashboard/deployment
gaps were assumed solved merely because code existed.

Our live test also found that Better Stack requires `X-Sentry-Auth` on the
Errors envelope request; self-authentication through the envelope's DSN alone
returned 401. Logs accepted HTTP 202. Both streams were subsequently accepted,
and the synthetic exception and numeric log record were independently queried.

The implementation follows [Better Stack HTTP ingestion](https://betterstack.com/docs/logs/ingesting-data/http/logs/)
and the [Sentry envelope protocol](https://develop.sentry.dev/sdk/foundations/envelopes/).
The stdlib transport preserves this project's Python 3.10, zero-runtime-dependency contract.

The reporting dashboard has six verified charts: events by environment, average
command duration, events by release, failed commands, the 95th percentile of
command duration, and event types. It includes synthetic traffic explicitly;
filter raw events to `environment=production` when assessing released usage.
The source extracts `command`, `event`, `release` and `environment` as labels,
and `duration_ms` with average, maximum and histogram aggregations. Counts use
`sum(logs_count)`, never `countMerge(events_count)`, which would count the extra
metric rows as additional commands. Duration charts use the extracted histogram
for percentiles, not an average labeled as a percentile. These are delivered
event counts, not installation counts or guaranteed total executions.
