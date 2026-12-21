# Better Stack reporting and opt-out

Fork for Linux (unofficial) sends privacy-limited wrapper errors and command
analytics to the project's Better Stack account **by default**. No account or
configuration is required. Reporting is always disabled by `--offline`.

## Opt out

Disable reporting before setup or at any later time:

```sh
fork-linux config set telemetry.enabled false
```

For a single invocation or launch environment, set
`FORK_LINUX_TELEMETRY_ENABLED=false`. The configuration command itself does not
send events. A saved opt-out survives upgrades. Re-enable with
`fork-linux config set telemetry.enabled true`.

```sh
fork-linux telemetry status --json
fork-linux telemetry test --json
```

The explicit test sends a synthetic error and command event under
`environment=telemetry-test`. Exit 0 means the configured endpoints accepted
all attempted deliveries, not that indexing finished. Exit 17 means delivery
was disabled, incomplete or failed. Check Errors and Logs independently.

## Destinations and custom accounts

`telemetry.errors_dsn=project` and `telemetry.logs_url=project` select the bundled
project destinations. Their ingestion-only client credentials are public, like
those used by browser logging clients; they are not Better Stack management
API tokens. They permit ingestion and must not be treated as proof that an event
came from an authentic installation. Manage quotas and abuse at the service.
No management API credential is shipped.

To use your own account, configure a separate Errors DSN and Logs HTTPS URL:

```sh
fork-linux config set telemetry.errors_dsn 'YOUR_ERRORS_DSN'
fork-linux config set telemetry.logs_url 'YOUR_LOGS_HTTPS_URL'
```

Supply that custom Logs source's token through
`FORK_LINUX_TELEMETRY_LOGS_TOKEN`. The bundled token is never reused for a custom
URL. An empty or invalid destination disables only its stream. Source checkouts
use `environment=development`; packages use `production`. Real-Fork/Wine tiers
suppress reporting, and unit tests disable and fake delivery.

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
The project Errors application removes the ingestion-enriched `user` object
(including IP addresses) before storing new events. Its exception transformation
preserves Better Stack's existing grouping program and appends `del(.user)`;
its application Logs transformation also removes that object. The separate HTTP
Logs source was independently checked and contained neither user nor IP fields.
Custom-account operators must configure their own ingestion privacy settings.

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
**3006566**, in the European region, team **657889**. Public client ingestion settings are bundled in `telemetry_defaults.py`;
management API credentials stay outside the repository and release artifacts.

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

The default-on v1.1.1 candidate was verified again on 2026-12-21 at
21:00:58 UTC: the unconfigured `telemetry test --json` command delivered both
streams, and independent queries confirmed the `1.1.1-dev` Errors event and
Logs row under `environment=telemetry-test`.

A cross-project ingestion check found that Better Stack enriched Errors events
with `user.ip_address`, despite the client sending no user data. After adding
the server-side transformation above, the synthetic error at 21:23:35 UTC on
2026-12-21 had neither `user` nor `user.ip_address`, with the intended
`environment=telemetry-test` preserved. Earlier synthetic verification events
predate that transformation; changing it does not rewrite stored history.
