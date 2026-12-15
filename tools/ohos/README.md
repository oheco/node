# Node.js 24.24.0 on HarmonyOS PC ARM64

This community port starts at the official `v24.24.0` tag
(`5ce7963b998f5e944b6f18def1dbe23e7e2e164d`). The branch is
`ohos/24.24.0` in [oheco/node](https://github.com/oheco/node).
The oheco revision is `24.24.0-ohos.1`; Node.js itself reports `v24.24.0`
and `openharmony/arm64`.

## Runtime and switching

After the release has reached the public index, install side by side before
changing the active interpreter:

```bash
oo update
oo install nodejs@24.24.0-ohos.1 --no-switch
node@24.24.0-ohos.1 --version
npm@24.24.0-ohos.1 prefix --global
```

Use `oo switch nodejs 24.24.0-ohos.1` to select this build. With the previous
version still installed, `oo switch nodejs 24.21.0-ohos.1` selects it again.
Check `npm prefix --global` after each switch. Global applications, including
DSH, normally live under that version's prefix. The package does not move
applications, replace a running process, or modify shell startup files.
The included npm/npx and Corepack wrappers resolve their own Node.js binary.

JavaScript applications do not need a compiler. To build native addons, put
Python 3 and the SDK's Clang, LLVM utilities, Ninja and `binary-sign-tool` on
PATH. Use private writable temporary storage in `TMPDIR`. The bundled node-gyp
checks the version of the adjacent headers, honors explicit `--nodedir`, and
defaults to Ninja on OpenHarmony. An explicit `MAKE` selects the Make backend.
Overriding `CC` or `CXX` transfers signing to your own compiler command.
Installing another npm or node-gyp may replace these adaptations. A Linux
ARM64 binary is not a HarmonyOS addon.

## Offline build

Use a fully populated Git checkout on the target device. The official tree
includes the pinned V8, ICU, OpenSSL, libuv, npm, Corepack and other build
inputs. No system Node.js is required for this step. Use native Python 3.14,
Git, zsh and the HarmonyOS SDK LLVM and Ninja commands. The compiler wrappers
must not be put on PATH. The build re-creates the tracked file modes under a
fresh, space-free `XDG_CACHE_HOME` path. `TMPDIR` must be a private directory,
not the shared home file system. Both environment variables must be absolute.

```bash
build="$XDG_CACHE_HOME/node-24.24.0-release"
python3 -B tools/ohos/build.py -j 4 "$build"
python3 -B tools/ohos/test-runtime.py "$build/out/Release/node"
python3 -B tools/ohos/test-v8.py "$build/out/Release/node"
```

GYP detects `sys.platform == 'ohos'` without a cross toolset. The native SDK
defaults to emulated TLS. The wrappers use native TLS and link libc++
statically. They clear any SDK-generated `.codesign` section before final
self-signing using `binary-sign-tool`. Signed outputs include build-time
executables, not just the installed binary. No stripping follows signing.

For full upstream acceptance prepare the development dependencies from the
committed `tools/doc/package-lock.json` in the private build tree using a
prefetched npm cache. These tools generate test examples; they do not ship
in the runtime. The harness stores independent logs, runs
the default JS suites, and builds and runs the native test binaries and
fixtures. `--only` selects a diagnostic subset, not release acceptance.

```bash
npm ci --offline --ignore-scripts --no-audit --no-fund --prefix "$build/tools/doc"
python3 -B tools/ohos/test-upstream.py "$build" "$build/qa-logs"
out="$XDG_CACHE_HOME/node-24.24.0-packages"
python3 -B tools/ohos/package.py --build-root "$build" --output "$out"
python3 -B tools/ohos/test-npm.py --archive "$out/node-v24.24.0-ohos.1-arm64.tar.gz"
python3 -B tools/ohos/test-install.py --candidate "$out/node-v24.24.0-ohos.1-arm64.tar.gz"
```

The package step uses the matching Git source checkout and the configured
build's signed binary and development configuration. Extract the archive into
a new private directory before running `tools/ohos/test-install.py --bin`
with its `bin` directory. The runtime and registry checks expect the local
SOCKS5 proxy on port 10808.

`--candidate` runs oo against a disposable index and cached candidate, next
to the previous public release. The test checks `--no-switch`, versioned
commands, npm prefixes, switching in both directions and cleanup. After
publication, `python3 -B tools/ohos/test-install.py --official` performs
the same checks in a new `OHECO_ROOT`, downloading both versions via the
public index. Neither mode changes the current user's installation.
