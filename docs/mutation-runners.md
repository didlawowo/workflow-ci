# Mutation runners

Mutation execution uses `UNTRUSTED_RUNNER` when explicitly configured,
otherwise the repository's existing `RUNNER`, then the conventional `arc-runner-<repository>` scale set.
Verification keeps its separate `trusted-runner` override and otherwise
uses `RUNNER`, then the conventional `arc-runner-<repository>` scale set. Issue-policy jobs follow the same
self-hosted fallback while preserving their explicit `runner` override.

The default follows the existing ARC naming convention, for example
`arc-runner-photo-analyser`. An existing `RUNNER` takes precedence;
set it for a nonstandard scale-set name. No extra variable or GitHub
Manager deployment is required for the existing conventional runners.

This changes scheduling, not trust: PR execution remains read-only with
a sanitized environment. Untrusted contributions require an appropriately
isolated, ephemeral execution runner; environment cleanup is not a VM
or network security boundary. Use `UNTRUSTED_RUNNER` for that dedicated
runner when needed. No mutation threshold or evidence check is relaxed.

Existing published tags are unchanged. Consumers pinned to an older tag
only receive the fix through a maintainer-published release containing it.

## ARC runner image contract

The workflow fast paths target the ARC worker image declared by `.arc-runner-version`.
For this release the contract is **v1.3.3**. The image deployment itself is owned by
`continuous-delivery`; workflow-ci only declares the expected toolchain and keeps
portable fallbacks for tools such as Trivy, Cosign and TruffleHog.

Do not update the cluster runner image implicitly from this repository. Validate the
workflow-ci release first, then update or roll back the ARC image in continuous-delivery.

## Protected project and evidence contract

The central resolver supports Python/Mutmut, Go/Gremlins and Node/Stryker.
`working-directory` is resolved inside the candidate checkout and applied to
both candidate configuration and protected-base configuration. Absolute paths
and symlink escapes are rejected. Python stages standalone pytest configuration
and the root conftest in the disposable `mutants/` tree; diagnostics come from
native `.meta` records, including killed mutants and Unicode method identifiers.

Execution depth and verdict scope retain their distinct existing meanings:
`high` broadens engine execution to touched modules; the ordinary PR verifier
checks the changed functions using the base project's source paths. A complete
sharded campaign, described below, additionally checks every expected mutant,
including mutants outside those changed functions. A missing diagnostic, stale
identity, inconsistent counter or unresolved selected mutant is always blocking.

Python mutation targets exclude `tests/` directories, `test_*.py` and `*_test.py`
modules, including tests colocated in configured source directories. Those tests
still execute against the production mutants; their assertions are not mutated.

Runner proxy settings are inherited through an explicit credential-free allowlist.
The central executor drops forge tokens, action command files and persistent HOME.
It does not choose an endpoint or add a fallback registry. Scratch is disposable.
An authenticated proxy URL cannot be passed to candidate code; infrastructure
must provide an endpoint usable by the isolated runner without exposing a secret.

### Optional PostgreSQL for the tests of a campaign

By default a campaign has no service: code that is only tested against a database
ends as `no_tests` or `survived`, and the gate stays red. A repository can set the
repository variable `MUTATION_POSTGRES_IMAGE` (for example `postgres:16-alpine`,
or an image that ships an extension) to give each shard of `mutation-campaign.yml`
a disposable PostgreSQL 13 or later. Without the variable no service starts and
nothing changes. A pull request cannot set it.

- The data of the server stays in memory (about 60 MB when empty, 1 GB at most) and disappears with
  the shard: the speed of the disk of the runner does not count.
- Tests receive `TEST_DATABASE_URL`, set before the first `conftest.py` is imported:
  the empty database `ci_test` of that service, with a superuser role created for the
  session. No other database setting passes the allowlist. Use this address as is: a
  test that connects as `postgres` escapes the isolation described below.
- A mutant failed by anything but its own change would count as killed. Every pytest
  session, hence every mutant, therefore starts on a server put back to its initial
  state: databases, roles, replication slots and origins, and changed settings of
  earlier sessions are removed, and `template1` is recreated from `template0` (what
  an image adds to it, or sets with `ALTER SYSTEM`, is lost). A process that outlived
  an earlier mutant cannot connect again.
- No reset covers everything, and Mutmut runs a different part of the tests for each
  mutant. Once all the mutants of a shard ran, the tests that failed therefore run
  again without a mutation, in a new process and on a server reset the same way (once
  for all the mutants with the same tests). If they fail there too, those mutants are
  `suspicious`, not killed. A test that fails at random can still kill a mutant, as
  without the service. The tests of a mutant run in the order of the whole suite, and
  of their file; one that needs the data of a test Mutmut did not select also ends as `suspicious`.
- For the same reason the mutants of a shard run one at a time, and each imports the
  project itself (Mutmut `forkserver` isolation without warm-up, whatever the project
  configures), so that none inherits a connection. Expect longer shards, `timeouts`
  if the project is slow to import and its tests are short, and raise
  `MUTATION_SHARD_PACE_SECONDS` if one reaches its timeout.
- A server that cannot be prepared, or that was interrupted before the tests failed,
  makes the mutant `suspicious`, which is blocking. So does a test that disconnects
  every client of the server. The scope, the thresholds and the verification are the
  same with or without the service.
- Only the central shard entrypoint provides the address. A repository with its own
  `.ci/mutation-shard.sh` gets none, and its database tests behave as without service.
- The runner must be able to start service containers. The single mutation job
  (`mutation-shards: 1`) and the Forgejo action do not provide this service.

### Individually reviewed equivalent survivors

A survivor remains `survived` in raw counts and in the published score. Acceptance
requires an entry in the **protected base** `.ci/mutation-equivalents.json`, keyed
by the native mutant ID, with `source`, `source_sha256`, `mutant_sha256` and a
nonempty `reason`. A candidate cannot approve its own ledger entry.

The execution runner must export `.quality/mutation-v2-review.json`:

```json
{
  "base_sha": "exact-base-sha",
  "head_sha": "exact-head-sha",
  "reviewed_equivalents": ["package.module.x_function__mutmut_1"],
  "mutants": {
    "package.module.x_function__mutmut_1": {
      "source": "src/package/module.py",
      "source_sha256": "sha256-of-exact-candidate-source-bytes",
      "mutant_sha256": "sha256-of-normalized-mutant-function",
      "mutant_source": "def x_function__mutmut_1(value):\n    return value\n"
    }
  }
}
```

Source paths are relative to the selected project. The verifier recomputes the
source hash and parses the supplied mutant as data. For the mutant digest it
renames the one identified function to `reviewed_function`, serializes it with
`ast.unparse`, and hashes the UTF-8 result. It compares both digests and the source
path to the protected ledger. Missing, extra, duplicate, stale or altered proofs
fail. No consumer review hook runs in the verification job. An older report that
only lists reviewed IDs is intentionally insufficient; the consumer runner must
first export the auditable function evidence and exact head SHA.

### Time budget of the single mutation job

The central Stryker runner replays the consumer's whole test command for every
mutant, so its duration follows the number of mutants. `mutation-policy.yml` and
`node-mutation-evidence.yml` therefore size the mutation step from the exact PR
scope: the lines Stryker is told to mutate (changed hunks at `medium`, whole changed
files at `high`) at `MUTATION_NODE_PACE_SECONDS` per line (default 40) plus
`MUTATION_NODE_SETUP_MINUTES` (default 15), between 45 and 360 minutes
(`.ci/mutation_run_budget.py`). Other engines keep 45 minutes. The step runs under
`.ci/mutation_deadline.py`, which stops the whole process group on expiry and says
so; the policy gate then reports a duration limit, or a cancellation, instead of a
generic failure. Both remain blocking. The job `timeout-minutes` is only a ceiling.

### Complete campaigns with bounded workers

Set `mutation-shards` on `quality-evidence.yml`, `ci.yml` or `mutation-policy.yml`
to use `mutation-campaign.yml`. The default `0` runs the campaign automatically
for Python repositories, sizing one to sixteen workers from the planned mutant
inventory (about one worker per 1,200 mutants). Set `1` to force one ordinary
mutation job, or a number from 2 to 16 to fix the worker count. The campaign
runs at most four workers concurrently (`max-parallel: 4`). Planning is bounded
to 45 minutes and verification to ten. Each worker is bounded to a timeout
derived from the plan (at least 45 minutes, at most 360; see
[mutation-shards.md](mutation-shards.md)). Automatic mode tolerates a scope with
no mutable changed function: an empty inventory becomes an empty one-worker
campaign instead of a failure, while a fixed worker count keeps the previous
error.

How the work is split, how long a campaign takes and which settings change it
are explained in [mutation-shards.md](mutation-shards.md).

This is a protected-runner protocol, not an automatic port of a consumer's native
mutation engine. Python repositories get the central entrypoints shipped by this
repository (`.ci/mutation-plan.sh`, `.ci/mutation-shard.sh`): they enumerate the
inventory with Mutmut's own operators, so no consumer script is required. The
planner skips sources it cannot process outside the PR scope, but Mutmut itself
rejects undecodable files inside the configured source paths: keep generated or
binary `.py` fixtures out of `source_paths`. A consumer may override them by
declaring reviewed entrypoints on the protected base:

- `.ci/mutation-plan.sh <output-json>` generates the **entire expected native
  mutant inventory**, without rewriting candidate sources or adding suppression
  pragmas. It receives the current base/head SHAs, depth and shard count; a shard
  count of `0` asks the planner to resolve `shard_count` inside the plan itself.
- `.ci/mutation-shard.sh <output-json>` reads `MUTATION_PLAN`, executes exactly the
  partition selected by `MUTATION_SHARD_INDEX` and `MUTATION_SHARD_COUNT`, and exports
  all individual statuses and raw counts. Nonzero execution exits fail the job.

Entrypoints run from the candidate project, but their executable and supporting
code must be resolved from the protected script's directory. No forge credentials
or action output files are passed to them. They write only their ordinary scratch
output argument. Preparation and verification use separate exact SHA checkouts.

Trusted policy integrity rejects any pull request that introduces, changes or
removes these entrypoints. One exception exists for repositories that are
themselves forks of an upstream project, where the default campaign would
mutate upstream code the fork does not maintain: such a pull request may
**add** `.ci/mutation-plan.sh` when the base branch has nothing at that path, as
a regular file inside the checkout. Fork status is read from the forge's
metadata for the base repository (`github.event.repository.fork` in the
`pull_request_target` payload), never from a candidate file; on any other
repository, or for any other value, the rule is unchanged. The exception covers
the plan only: changing or removing it later, and `.ci/mutation-shard.sh` or
`.ci/mutation.sh`, stay violations. Entrypoints always run from the protected
base, so the added plan does not run in the pull request that introduces it; it
applies from the first pull request after merge, in the unprivileged campaign
job, without forge credentials. The integrity check cannot judge which code a
plan selects: reviewing that scope belongs to the review of the pull request
that adds it, which should contain nothing else. Decision recorded on
[issue #274](https://github.com/didlawowo/workflow-ci/issues/274).

The plan schema is:

```json
{
  "schema_version": 1,
  "base_sha": "exact-base-sha",
  "head_sha": "exact-head-sha",
  "working_directory": ".",
  "shard_count": 2,
  "sources": {"src/package/module.py": "sha256-of-source-bytes"},
  "mutants": {
    "package.module.x_function__mutmut_1": {
      "source": "src/package/module.py",
      "mutant_sha256": "sha256-of-normalized-mutant-function"
    }
  }
}
```

The planner must include every generated mutant in the selected campaign. The
central verifier validates source identities against a fresh exact head checkout.
The plan digest is SHA256 of `json.dumps(plan, sort_keys=True,
separators=(",", ":"), ensure_ascii=True).encode()`. Mutant ownership is
`int(sha256(mutant_id.encode()).hexdigest(), 16) % shard_count`.

Each worker exports `shard_index`, `shard_count`, `plan_sha256`, `base_sha`,
`head_sha`, integer `exit_code: 0`, `stats`, and `mutants`. Each mutant record has
its expected `mutant_sha256` and a status: `killed`, `survived`, `timeouts`,
`no_tests`, `suspicious`, `not_covered`, `skipped`, `other_bad`, `segfault`, or
`check_was_interrupted_by_user`. `stats` includes at least `killed`, `survived`,
`total`, and every nonzero status counter. Survivors additionally require the
individual `review` object described above, limited to that worker's survivors.

Aggregation requires every worker and every planned mutant exactly once, with
matching content hashes, identities, counters and partition ownership. It rejects
failed, partial or duplicate campaigns; all unresolved states block. Equivalents
are checked separately across the entire campaign, including unchanged functions,
and keep their raw survived count. The PR scope receives only its corresponding
proofs after campaign-wide verification; outside-scope proofs cannot mask an
unreviewed survivor or invalidate an otherwise complete audited campaign. The final report includes
`campaign.complete`, `expected_mutants`, the plan digest, and `raw_stats`.

Campaign artifacts are required execution transport, unlike best-effort diagnostic
uploads. An unavailable or incomplete artifact transfer fails the campaign; it
cannot certify a partial run. Artifact names include the run attempt to prevent a
retry from mixing fragments from different executions. Single-job evidence keeps
its bounded compressed job-output transport and remains independent of diagnostic
artifact availability.

Consumer runner adoption and a real full native campaign remain consumer-side
validation steps after a published central release. Central protocol tests alone
do not certify an Ioniq campaign of approximately 55,000 mutants.
