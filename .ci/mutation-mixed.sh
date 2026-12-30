#!/usr/bin/env bash
# Both commands inherit the sanitized environment and share the job deadline.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
if [[ -L .quality || -e .quality/gremlins.json || -L .quality/gremlins.json || -e .quality/stryker.json || -L .quality/stryker.json ]]; then
  echo "::error::Mixed mutation requires fresh Gremlins and Stryker evidence."
  exit 1
fi

"$@"
if [[ ! -s .quality/gremlins.json || -L .quality/gremlins.json || -L .quality ]]; then
  echo "::error::Missing or unsafe Gremlins evidence for mixed mutation."
  exit 1
fi

go_digest="$(sha256sum .quality/gremlins.json)"
if [[ -L .quality/stryker.json ]]; then
  echo "::error::Unsafe Stryker evidence path."
  exit 1
fi
case "${MUTATION_WORKING_DIRECTORY:-.}" in
  .) export MUTATION_WORKING_DIRECTORY=web ;;
  *) export MUTATION_WORKING_DIRECTORY="${MUTATION_WORKING_DIRECTORY%/}/web" ;;
esac
echo "::notice::Changed web sources require Stryker in $MUTATION_WORKING_DIRECTORY."
MUTATION_MIXED_WEB=true bash "$HERE/mutation-node.sh"
if [[ "$go_digest" != "$(sha256sum .quality/gremlins.json)" ]]; then
  echo "::error::Gremlins evidence changed during Stryker execution."
  exit 1
fi
