# Template-driven client integration

Requires lmscript >= 0.2.501 (or lmscript-mono >= 2026-12-01). Engines <= 0.2.444 are unsupported. The sole CI version pin is [compiler.version](../compiler.version).

`templates.lms` constructs GCS bucket labels, JSON object content, Pub/Sub message
attributes, and an IAM/auth configuration using multiline `_json_` blocks. The
context includes quotes, Unicode, backslashes, numeric/list values and a literal
`${opaque}`. `expand()` constructs the permission resource path; JSON is
never assembled with string expansion.

Run from the repository root after building gcpsim and downloading the pinned
client (`python3 scripts/download-client.py`):

```sh
npm install --prefix .cache/templates --no-save --package-lock=false "@lmctl-ai/lmctl@$(tr -d '\r\n' < compiler.version)"
LMSCRIPT_BIN="$PWD/.cache/templates/node_modules/@lmctl-ai/lmctl/bin/lmscript" \
python3 scripts/test-templates.py dist/gcpsim dist/lmgcp
```

For the mono engine, set `LMSCRIPT_BIN=$HOME/lmctl-mono/bin/lmscript` instead.
For JVM testing, replace `dist/gcpsim` with `dist/quarkus-app/quarkus-run.jar` and
set `JAVA` if needed. Windows uses the `.exe` simulator/client paths; the harness
invokes compiler JavaScript entrypoints with Node, avoiding shell wrappers.

The harness owns three temporary server lifetimes: open mode without credentials,
bearer-enforced mode using the generated policy, and a restart with a tightened
policy against the same persisted state and port. The pinned lmgcp release supports invocation manifests. The examples execute
through `run_lmcode`, and the harness independently asserts HTTP statuses, bucket labels, object
metadata/content, and published message data/attributes. The project storage
binding permits the round trip; explicit deny overrides it for deletion and a
separate bucket read. The harness fails if the pinned client lacks the protocol
or any resource assertion fails. Temporary files and servers are cleaned up.

## lmcode invocation

`templates-client.lms` reads the generated JSON fixture, constructs one typed
lmcode program, and executes it once through `run_lmcode`. It writes no bytecode
artifact. The SDK install is pinned to lmgcp v0.1.17.

The IAM configuration is a local emulator fixture, not a production GCP policy.
Only dummy bearer credentials are used. See [auth scope](../docs/auth.md).

## Wave 13 review and scenarios

Current engines return opaque `Data` from `_json_`; the example explicitly calls
`.value()` before accessing fields or writing JSON. Both the mono engine and the
global engine are supported without changing global tools. CI installs the exact version in `compiler.version` and runs this harness on
JVM and native binaries.

The harness reports **15 scenario groups**: three structured-denial/fixture/placeholder checks, three
round-trip groups in each of open and enforce mode, three negative-auth groups,
and three policy-rotation checks. Each group asserts results before printing PASS.

- GCS object content is compared as exact UTF-8 bytes, not only parsed JSON.
- Pub/Sub subscription settings, message bytes and attributes are checked through
  independent REST calls. A second fanout subscription is pulled by lmgcp in the
  host session that created it, as required by its ownership ledger. The returned
  hostile payload must equal the template value. Since lmgcp's pull API exposes
  strings but no ack IDs, the REST observer exercises templated deadline reset,
  redelivery and acknowledgment, then proves no duplicate delivery remains.
- A `_json_` credential fixture changes one bit of the bearer token. REST must
  return 401/UNAUTHENTICATED and the real client must fail with status 401.
- A second `_json_` policy overwrites the same `auth.json`, adding an explicit
  object-read deny while keeping credentials and IAM bindings. The existing
  process still allows the read; after restart the same URI/token gets
  403/PERMISSION_DENIED through REST and a controlled client failure. Bucket/list
  checks confirm that the object still exists after restart.

All generated ordinary fields and policy values/keys must contain no `${`.
The brief also requires a literal `${opaque}` in hostile content: precisely four
content fields are checked against exact expected strings, then that single
intentional marker is exempted from the leftover check. Unknown markers, extra
markers, and markers in keys are rejected; negative fixtures prove the guard.
The same hostile string contains quotes, a backslash and Unicode and survives
both object storage and client message consumption unchanged.

Client failures must match the structured `ok=false`, `phase=app`, `code=APP_FAIL` envelope and either parsed vendor code/status/message fields or the exact Google SDK auth summary. The pinned host has no separate HTTP-status field. Regression fixtures reject ports containing 401/403, transport failures, missing fields, successes, and the wrong auth status. Policies use `Action`; the parser retains `ActionGlob` compatibility. Open mode must omit auth-config flags and environment variables.
