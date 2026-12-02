# Validation record

All five platforms passed in [CI run 40978406438](https://github.com/lmctl-ai/gcpsim/actions/runs/40978406438),
for commit `d983f408cb2022aeee6f582050cc73a39e8dbdd5` (tag `v0.1.0`).
Completed 2026-10-30 UTC, 2026-10-29 America/Chicago.

| Platform | JVM suite | Native suite |
|---|---|---|
| Linux x64 | PASS | PASS |
| Linux arm64 | PASS | PASS |
| macOS x64 | PASS | PASS |
| macOS arm64 | PASS | PASS |
| Windows x64 | PASS | PASS |

The integration gate runs against both the JVM distribution and standalone
native executable. It uses gcloud 543.0.0 with isolated configuration, fake
access tokens, explicit loopback endpoints, and no real GCP credentials.

Checks:

- 12 CLI checks: version, UTF-8 help, invalid commands and invalid options.
- Occupied port returns exit 3 and a JSON error envelope.
- `start` alias works; a persistent bucket survives a process restart.
- GCS bucket creation, binary upload, byte-exact download, and deletion.
- Pub/Sub topic/subscription creation, publish, pull, acknowledgement, and deletion.
- Owned emulator process is stopped after the test, including failure paths.

Local Linux ARM64 verification additionally downloaded a CI-built executable,
ran it from an isolated temporary working directory, and passed the same checks.
The executable is an ELF binary; the test launches it directly without a JVM.

## Packaging issues resolved

- 4 GiB native-build heap was insufficient: analysis spent minutes in full GC.
  With 6 GiB, Linux x64 compilation completed in 4m24s, with peak RSS 7.23 GB.
  Allow RAM beyond the Java heap for compiler and Maven overhead. The standard
  macOS arm64 runner needed 25m24s for a cold native build. The native cache
  avoids recompiling unchanged inputs, while the test suite always runs again.
- Windows gcloud's path globbing missed `RUNNER~1` short directory names.
  The harness uses an isolated working directory and relative payload names.
- Windows native compilation must defer docker-java's Unix `DomainSocket`
  initialization. The appended flag preserves upstream's other native flags.
- Overlay source reading and captured process output must explicitly use UTF-8
  on Windows; relying on the system code page corrupts help text.

This is a REST GCS/Pub/Sub compatibility gate, not a full GCP conformance suite.
Upstream gRPC services and Docker-backed data planes are not independently
validated here. lmgcp external-endpoint integration is deferred until that host
supports an external emulator rather than only its own fake or real GCP.

## Release verification

[Release run 40981605819](https://github.com/lmctl-ai/gcpsim/actions/runs/40981605819)
restored the native caches and reran both test tiers on all five platforms before
publishing [v0.1.0](https://github.com/lmctl-ai/gcpsim/releases/tag/v0.1.0).
The published Linux ARM64 executable was downloaded again, verified against the
published `SHA256SUMS`, and executed successfully with `--version`.

## Wave 11 JVM validation

Local Java 25 validation passed CLI (14 cases), lifecycle/persistence/occupied
port checks, and the existing gcloud GCS/Pub/Sub suite. The new auth suite passed:
malformed startup fixtures; missing/wrong/malformed bearer credentials; statement
allow and deny; explicit deny overriding statements and upstream IAM bindings;
wildcard action/resource matching; empty policy default deny; auth-only mode;
unsupported REST/gRPC transport rejection; and no token leakage.

A source-built lmgcp from the Wave 11 client changes completed GCS bucket creation,
SDK multipart upload, byte-exact download, topic/subscription creation, publish and
pull against the gcpsim JVM process. Independent REST reads found the client-created
object and topic. The CLI returned application failure for both 401 and 403.
Release-binary and native validation will be recorded after CI completes.

The final local client run used source-built lmgcp v0.1.9. Its full existing suite
passed all 58 checks, including 40 numbered examples, account inventory/plotting,
schema parity, memory limits, and comparison fixtures. The unnumbered inventory
example had two pre-existing CI problems (CSV delimiter and cost-lab assumptions);
these were corrected before the replacement release tag.

The CI-built Linux ARM64 native artifact from run `40992492411` also passed the
complete lmgcp integration and auth suite locally. CLI authentication and permission
failures use exit **4** with JSON `APP_FAIL`; success uses exit 0.

Pinned client release: [lmgcp v0.1.9](https://github.com/lmctl-ai/lmgcp/releases/tag/v0.1.9),
source `db4f5193ce8258b2ef16e035743da9f7fc4816a6`. Its [release workflow](https://github.com/lmctl-ai/lmgcp/actions/runs/40992609393)
passed all five platforms. Release SHA-256 values are committed in `client.lock.json`.
A final vendor-table review corrected Pub/Sub create checks to use the containing
project; the tests now require an exact project match and deny cross-project creation.
The earlier gcpsim native run was canceled so the corrected source can be rebuilt.

Additional authorization regressions reproduced failures in the earlier native
artifact before fixes: an object name containing a newline bypassed wildcard Deny
when a binding allowed creation, and metadata in a later multipart part could
misdirect the authorization check. The overlay now uses newline-aware globs and
reads the first multipart metadata part, including upstream's absent/null-name
query fallback. These cases are included in every JVM/native auth test run.

## Wave 11 final implementation: v0.2.0

Source commit `3efc4dd770d7f27d3fa45e742de226e765b046e2` passed the complete
[main workflow](https://github.com/lmctl-ai/gcpsim/actions/runs/40995924220).

| Platform | JVM CLI, lifecycle, gcloud, auth + lmgcp | Native CLI, lifecycle, gcloud, auth + lmgcp |
| --- | --- | --- |
| Linux x64 | PASS | PASS |
| Linux ARM64 | PASS | PASS |
| macOS x64 | PASS | PASS |
| macOS ARM64 | PASS | PASS |
| Windows x64 | PASS | PASS |

The auth matrix passed on all five platforms, for both JVM and native builds:

| Case | Result |
| --- | --- |
| Missing, malformed, and unknown bearer tokens on GCS/Pub/Sub | 401 UNAUTHENTICATED |
| Configured token with an applicable allow statement/binding | Success |
| Principal mismatch, unmatched resources, empty policies | 403 PERMISSION_DENIED |
| Explicit Deny vs statement allow and upstream binding allow | Deny wins |
| Wildcard actions/resources, including newline-containing object names | PASS |
| First multipart metadata part and null-name query fallback | Correct resource enforced |
| Pub/Sub create on containing project and cross-project denial | PASS |
| Unsupported services/transports and IAM mutations in enforce mode | Rejected |
| Malformed startup configuration | Exit 2; no token echo |
| lmgcp authentication/permission failure | Exit 4, JSON APP_FAIL; no token leakage |
| No policy section vs explicitly empty policy section | Auth-only allow vs default deny |

Integration evidence: the pinned **lmgcp v0.1.9 release binary** created a bucket,
uploaded `hello.txt` through the GCS SDK, and downloaded the exact
`gcpsim-roundtrip` payload. It created a topic and subscription, published
`gcpsim-message`, and pulled the same message. Independent simulator REST reads
found the client-created object and topic. Every test owns a fresh emulator
process, so the client's internal fake cannot satisfy those checks.

The Linux ARM64 native binary also passed this suite locally with the downloaded,
checksum-verified client. Its SHA-256 is
`c5f131260e2f19d7f74f338680360be747e38f70f9c04b26fd023e246d756c15`.
The macOS ARM64 cold native build took 30m38s; its native tests passed in 16s.
See [auth configuration and limits](auth.md) for the finite REST mapping and
deferred full-cloud IAM/OAuth behavior.

Published [gcpsim v0.2.0](https://github.com/lmctl-ai/gcpsim/releases/tag/v0.2.0)
on 2026-10-30 at 04:11:10 UTC. The [release workflow](https://github.com/lmctl-ai/gcpsim/actions/runs/40999994470)
reused the exact native caches, reran the complete JVM/native suites on all five
platforms, and published five binaries, both license files, both provenance locks,
and `SHA256SUMS` (10 assets). A fresh download of the published Linux ARM64 binary
and `client.lock.json` passed checksum verification and matched the tested local
artifacts byte-for-byte. The binary reports `gcpsim 0.2.0 (floci-gcp 0.11.0)`.

## Wave 12: JSON templates and response escaping

The current mono engine and npm lmscript 0.2.444 both passed the template-driven
JVM integration in open/enforce modes. The pinned v0.1.9 lmgcp client consumes
JSON context through the isolated 0.2.420 v5 adapter; no global tool is modified.
Independent REST reads verify status codes, bucket labels, object metadata and
JSON contents, and Pub/Sub data/attributes. IAM bindings allow the round trip;
explicit denies and missing credentials retain GCP 403/401 envelopes. The client
retains APP_FAIL/exit 4 on denial. Existing JVM auth regressions pass unchanged.

Owned error construction now uses a Java text block with each string encoded by
Jackson before substitution. A focused test verifies quotes, Unicode, control
characters, opaque placeholders, and attempted JSON structure injection. Both
BearerGuard and PermissionFilter use the helper; upstream response code is
unchanged. CI runs the templates against JVM and native binaries on all five
platforms, plus the focused renderer test after each JVM build.

Wave 12 source commit `489645bc88a59555b0eb934243f5a9c74f46f754` passed the
[complete five-platform CI run](https://github.com/lmctl-ai/gcpsim/actions/runs/41002590110):
Linux x64/ARM64, macOS x64/ARM64, and Windows x64. Every platform passed JVM and
native CLI, lifecycle, real gcloud, auth/client, and template tests. The freshly
built CI Linux ARM64 artifact additionally passed open/enforce template tests
locally with `~/lmctl-mono/bin/lmscript`. The existing v0.2.0 release and pinned
lmgcp v0.1.9 release remain unchanged; Wave 12 ships on main.


## lmgcp client pin

`client.lock.json` pins lmgcp v0.1.9, the latest release. That binary still
exposes `--dsl`, not `--lmcode`; client-dependent auth cases skip with a clear
message until a release supports `--lmcode`. The simulator server checks still
run.

## Wave 13 review and deeper template coverage

Review found a current-engine failure: `_json_` returns opaque `Data`, so field
access requires `.value()`. The existing fixture also lacked a leftover guard,
compared GCS bodies only as parsed JSON, lacked template-driven tampered-token
and restart/rotation cases, and did not pull messages through lmgcp. Existing
GCS/Pub/Sub calls, open/enforce runs, vendor error assertions, escaping fixtures,
non-JSON `expand()` and the Java error renderer remain covered.

The expanded harness reports 14 scenario groups, documented in
[the example guide](../examples/README.md#wave-13-review-and-scenarios). It adds
exact object bytes, current-engine Data unwrapping, explicit placeholder checks
with a narrowly scoped literal `${opaque}` exception, a one-bit credential
mutation, persistent-state policy rotation, and client subscription consumption
plus templated REST redelivery/acknowledgment. The client stays pinned to v0.1.17;
no simulator implementation or CI engine selection changed.

Local validation: all 14 groups passed on the current-source JVM build and the
checksum-verified v0.2.23 Linux ARM64 native binary under both mono and global
lmscript (56 group passes across four runs). Existing native auth/client and
Pub/Sub acknowledgment regressions, the focused JVM error-renderer test, and
the release-version contract test also passed. Global tools were not modified.

Final CI evidence: source commit `60e3e72d9a4a8e382de19245284034508e785eab`
passed [run 46794182469](https://github.com/lmctl-ai/gcpsim/actions/runs/46794182469)
on all five platforms (Linux x64/ARM64, macOS x64/ARM64, Windows x64), with both
JVM and native tests: 14 template groups × 10 targets = 140 CI group passes.
All existing CLI, lifecycle, gcloud, auth/client, Pub/Sub acknowledgment,
error-renderer and release-version checks passed as well. Automatic publication
of [v0.2.25](https://github.com/lmctl-ai/gcpsim/releases/tag/v0.2.25) completed with
10 release assets. The prior main run 44579476902 had failed on all five
platforms at the opaque-Data access now corrected by this review.

## Wave 14 cross-review follow-ups

- R1: `compiler.version` is the sole CI npm pin; the README and example headers
  declare lmscript >= 0.2.501 (or mono >= 2026-12-01). Data blocks use immediate
  `.value()` unwrapping; no old-engine serialization shim is retained.
- R2: open mode plus an auth config (CLI or environment) exits 2 with a clear
  constant message before reading the file. Six CLI/env cases cover valid and
  nonexistent config paths, including a CLI mode overriding the environment.
- R3/L1/L2: policies use `Action`, literal JSON values are written literally,
  and a commented boolean `check` wraps the pinned host's `assert_close` helper.
- R4/M3: client denial checks require the app-error envelope. Embedded vendor
  JSON is parsed and code/status/message checked; SDK summary messages must
  match exactly. Seven negative fixtures reject port digits, malformed or
  successful envelopes, wrong status, and wrong envelope code/phase.
- R5/R6: the pinned real client remains compiled and executed in the JVM/native
  template suite, schema probe failures remain fatal, and argument reads are
  guarded. No engine/client skip path was added.
- L4: PermissionFilter independently verifies the Bearer scheme before token
  extraction. Eight direct filter cases bypass BearerGuard so the regression
  cannot be masked by the earlier HTTP guard. The test failed against the old
  filter on a seven-character non-Bearer prefix, as expected.

The expanded template runner reports 15 scenario groups. CLI tests now report
20 checks. The existing focused JVM test runner also executes the eight direct
filter cases alongside the JSON error-renderer check.

Local validation passed on the rebuilt JVM: 20 CLI checks, eight direct filter
cases, the error-renderer test, the existing auth/client suite (including
Firestore gRPC), and all 15 template groups under both the pinned npm engine
and mono. The newest npm release verified for this change is 0.2.501.

Final evidence: source `2e0ca40b99376b6a00c674f336e6501129af4bfc` passed
[CI run 46804122473](https://github.com/lmctl-ai/gcpsim/actions/runs/46804122473)
on Linux x64/ARM64, macOS x64/ARM64, and Windows x64. Each JVM/native target
passed 15 template groups and 20 CLI checks: 150 template group passes and
200 CLI checks total. Each JVM job passed the eight direct filter cases
(40 total), plus error-renderer and existing regression suites. Automatic
[v0.2.26 publication](https://github.com/lmctl-ai/gcpsim/releases/tag/v0.2.26)
succeeded. The published ARM64 binary was checksum-verified locally, refreshed
in `dist`, and confirmed to reject open/config conflicts with exit 2.
