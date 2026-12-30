#!/usr/bin/env bash
set -euo pipefail
LIMITS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/mutation_limits.py"

BASE_SHA="${MUTATION_BASE_SHA:-}"
HEAD_SHA="${MUTATION_HEAD_SHA:-}"
DEPTH="${MUTATION_DEPTH:-medium}"
WORKDIR="${MUTATION_WORKING_DIRECTORY:-.}"
TEST_COMMAND="${MUTATION_NODE_TEST_COMMAND:-}"

[[ -n "$BASE_SHA" && -n "$HEAD_SHA" ]] || {
  echo "::error::Node mutation requires MUTATION_BASE_SHA and MUTATION_HEAD_SHA."
  exit 1
}
case "$DEPTH" in
  medium|high) ;;
  *) echo "::error::Unsupported MUTATION_DEPTH=$DEPTH"; exit 1 ;;
esac

ROOT="$(pwd -P)"
if [[ "$WORKDIR" == /* ]]; then
  echo "::error::Node mutation working-directory must be relative."
  exit 1
fi
PROJECT="$(cd "$ROOT/$WORKDIR" && pwd -P)"
case "$PROJECT" in
  "$ROOT"|"$ROOT"/*) ;;
  *) echo "::error::Node mutation working-directory escapes the checkout."; exit 1 ;;
esac
[[ -f "$PROJECT/package.json" ]] || {
  echo "::error::No package.json under mutation working directory: $WORKDIR"
  exit 1
}

mkdir -p "$ROOT/.quality"

mapfile -t CHANGED < <(
  git diff --name-only --diff-filter=ACMR "$BASE_SHA...$HEAD_SHA" -- "$WORKDIR" |
    grep -E '\.(js|jsx|ts|tsx)$' |
    grep -Ev '(^|/)(test|tests|__tests__|node_modules|dist|build)/|\.(test|spec)\.(js|jsx|ts|tsx)$' || true
)

if (( ${#CHANGED[@]} == 0 )); then
  python3 - "$BASE_SHA" "$HEAD_SHA" "$DEPTH" <<'PY'
import json
import sys
from pathlib import Path

Path('.quality/stryker.json').write_text(
    json.dumps({
        'engine': {'name': 'stryker', 'version': '9.6.1'},
        'depth': sys.argv[3],
        'scope': {'base_sha': sys.argv[1], 'head_sha': sys.argv[2], 'no_targets': True},
        'stats': {'killed': 0, 'survived': 0, 'timeouts': 0, 'not_covered': 0, 'total': 0},
    }, indent=2, sort_keys=True) + '\n',
    encoding='utf-8',
)
PY
  echo "::notice::No changed Node/TS production files; Stryker skipped."
  exit 0
fi

mutate_entries=()
for repo_file in "${CHANGED[@]}"; do
  project_file="${repo_file#${WORKDIR%/}/}"
  if [[ "$WORKDIR" == "." ]]; then
    project_file="$repo_file"
  fi
  if [[ "$DEPTH" == "high" ]] && [[ "${MUTATION_CHANGED_LINES_ONLY:-false}" != true ]]; then
    mutate_entries+=("$project_file")
    continue
  fi
  ranges=()
  found=false
  while IFS= read -r hunk; do
    [[ -n "$hunk" ]] || continue
    start="${hunk%% *}"
    count="${hunk#* }"
    [[ "$count" != "$hunk" ]] || count=1
    [[ -n "$count" ]] || count=1
    if (( count > 0 )); then
      ranges+=("$project_file:$start-$((start + count - 1))")
      found=true
    elif [[ "${MUTATION_CHANGED_LINES_ONLY:-false}" == true ]]; then
      # A deletion has no candidate range. Never discard it in a mixed diff.
      found=false
      break
    fi
  done < <(
    git diff --unified=0 "$BASE_SHA...$HEAD_SHA" -- "$repo_file" |
      sed -nE 's/^@@ -[0-9]+(,[0-9]+)? \+([0-9]+)(,([0-9]+))? @@.*/\2 \4/p'
  )
  if [[ "$found" == false ]]; then
    mutate_entries+=("$project_file")
  else
    mutate_entries+=("${ranges[@]}")
  fi
done

printf 'Node mutation targets (%s):\n' "$DEPTH"
printf '  - %s\n' "${mutate_entries[@]}"

if [[ -z "$TEST_COMMAND" ]]; then
  if [[ -f "$PROJECT/bun.lock" || -f "$PROJECT/bun.lockb" ]]; then
    TEST_COMMAND="bun run test"
  elif command -v npm >/dev/null 2>&1; then
    if [[ -f "$PROJECT/pnpm-lock.yaml" ]]; then
      TEST_COMMAND="pnpm test"
    elif [[ -f "$PROJECT/yarn.lock" ]]; then
      TEST_COMMAND="yarn test"
    else
      TEST_COMMAND="npm test"
    fi
  else
    echo "::error::No default Node test command available."
    exit 1
  fi
fi

SCRATCH="$(mktemp -d "${RUNNER_TEMP:-/tmp}/workflow-ci-stryker.XXXXXX")"
trap 'rm -rf "$SCRATCH"' EXIT
TOOLS="$SCRATCH/tools"
REPORT="$SCRATCH/report.json"
CONFIG="$SCRATCH/config.json"
mkdir -p "$TOOLS"

# Install the consumer in the same sanitized environment as the mutation run.
# Lockfiles and registry selection stay unchanged.
(
  cd "$PROJECT"
  if [[ -f bun.lock || -f bun.lockb ]]; then
    bun install --frozen-lockfile
  elif [[ -f pnpm-lock.yaml ]]; then
    pnpm install --frozen-lockfile
  elif [[ -f yarn.lock ]]; then
    yarn install --frozen-lockfile
  elif [[ -f package-lock.json || -f npm-shrinkwrap.json ]]; then
    npm ci --no-audit --no-fund
  else
    echo "::error::Node mutation requires a dependency lockfile."
    exit 1
  fi
)

cat > "$TOOLS/package.json" <<'JSON'
{
  "private": true,
  "dependencies": {
    "@stryker-mutator/core": "9.6.1",
    "typescript": "5.6.3"
  }
}
JSON

if command -v bun >/dev/null 2>&1; then
  (cd "$TOOLS" && bun install --no-progress)
elif command -v npm >/dev/null 2>&1; then
  (cd "$TOOLS" && npm install --ignore-scripts --no-audit --no-fund)
else
  echo "::error::Neither bun nor npm is available to provision Stryker."
  exit 1
fi

# Memory bound per test process (#288): the command runner counts a test that
# ran out of memory as killed. The central guard runs it under the data limit,
# caps the V8 heap below it, and reports exhaustion as survived plus a marker.
MEMORY_MARKER="$ROOT/.quality/mutation-memory-exhausted"
rm -f "$MEMORY_MARKER"
CHILDREN="$(python3 "$LIMITS" children)"

python3 - "$CONFIG" "$REPORT" "$TEST_COMMAND" "$LIMITS" "$MEMORY_MARKER" "$CHILDREN" "${mutate_entries[@]}" <<'PY'
import json
import shlex
import sys
from pathlib import Path

config, report, command, limits, marker, children, *mutate = sys.argv[1:]
bounded = (
    'export NODE_OPTIONS="${NODE_OPTIONS:+$NODE_OPTIONS }--max-old-space-size=3072"; '
    + command
)
guarded = ' '.join(
    shlex.quote(part)
    for part in (sys.executable, limits, 'guard', '--marker', marker,
                 '--memory-exit', '0', '--', 'sh', '-c', bounded)
)
payload = {
    'mutate': mutate,
    'testRunner': 'command',
    'commandRunner': {'command': guarded},
    'coverageAnalysis': 'off',
    'reporters': ['clear-text', 'json'],
    'jsonReporter': {'fileName': report},
    'thresholds': {'high': 100, 'low': 100, 'break': 100},
    'concurrency': min(2, int(children)),
    'timeoutMS': 20000,
    'timeoutFactor': 2,
}
Path(config).write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')
PY

set +e
(cd "$PROJECT" && PATH="$TOOLS/node_modules/.bin:$PATH" stryker run "$CONFIG")
stryker_rc=$?
set -e

if [[ -s "$MEMORY_MARKER" ]]; then
  echo "::error::A Node test process reached the per-process memory limit; its mutant is not counted as killed."
  exit 1
fi

[[ -s "$REPORT" ]] || {
  echo "::error::Stryker did not produce mutation evidence (exit=$stryker_rc)."
  exit 1
}

python3 - "$REPORT" "$ROOT/.quality/stryker.json" "$BASE_SHA" "$HEAD_SHA" "$DEPTH" "$stryker_rc" <<'PY'
import json
import os
import sys
from collections import Counter
from pathlib import Path

raw_path, out_path, base, head, depth, rc = sys.argv[1:]
raw = json.loads(Path(raw_path).read_text(encoding='utf-8'))
mutants = []
for value in (raw.get('files') or {}).values():
    mutants.extend(value.get('mutants') or [])

statuses = Counter(str(item.get('status') or '') for item in mutants)
killed = statuses['Killed']
survived = statuses['Survived']
timeouts = statuses['Timeout']
not_covered = statuses['NoCoverage']
other_bad = sum(
    count for status, count in statuses.items()
    if status not in {'Killed', 'Survived', 'Timeout', 'NoCoverage', 'Ignored'}
)
mixed = os.environ.get('MUTATION_MIXED_WEB') == 'true'
if mixed:
    other_bad += statuses['Ignored']
total = killed + survived + timeouts + not_covered + other_bad

payload = {
    'engine': {'name': 'stryker', 'version': '9.6.1'},
    'depth': depth,
    'scope': {'base_sha': base, 'head_sha': head, 'no_targets': False},
    'stats': {
        'killed': killed,
        'survived': survived,
        'timeouts': timeouts,
        'not_covered': not_covered,
        'other_bad': other_bad,
        'total': total,
    },
}
if mixed:
    payload['engine']['ignored'] = statuses['Ignored']
Path(out_path).write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8')

print(f"Stryker evidence: {payload['stats']}")
if total <= 0:
    raise SystemExit('mutation gate failed: no Node mutants were measured')
if survived or timeouts or not_covered or other_bad:
    raise SystemExit(
        'Node mutation gate failed: '
        f'survived={survived}, timeouts={timeouts}, not_covered={not_covered}, other_bad={other_bad}'
    )
if int(rc) != 0:
    raise SystemExit(f'Stryker returned unexpected exit code {rc}')
PY
