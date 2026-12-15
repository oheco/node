#!/usr/bin/zsh -f
# Resolve oo aliases first. Lifecycle scripts must also see this Node on PATH.
set -eu
bin=${0:A:h}
case ${0:A:t} in
  npm)      entry=npm/bin/npm-cli.js ;;
  npx)      entry=npm/bin/npx-cli.js ;;
  corepack) entry=corepack/dist/corepack.js ;;
  *) exit 64 ;;
esac
export PATH="$bin:$PATH"
exec "$bin/node" "$bin/../lib/node_modules/$entry" "$@"
