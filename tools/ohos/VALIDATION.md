# HarmonyOS ARM64 validation

## Scope and build inputs

Target: HarmonyOS PC on AArch64, HongMeng Kernel 1.13.0. This record covers
the tested terminal environment, not every HarmonyOS device or app sandbox.
No cross toolset, system JavaScript runtime, Linux binary dependency or
prebuilt snapshot is used to compile the runtime.

* Upstream: [Node.js v24.24.0](https://github.com/nodejs/node/tree/v24.24.0),
  commit `5ce7963b998f5e944b6f18def1dbe23e7e2e164d`.
* Build inputs: `8cf64a875004512d2077b315c3979d60350abb77` on `ohos/24.24.0`.
  The updated tests and packaging checks through `72773012b3` do not change
  any runtime source, compiler option or installed program.
* Toolchain: OHOS SDK command-line tools 26.0.0.201, Clang and LLD 15.0.4,
  libc++ 15, Python 3.14.7, Ninja 1.13.2, zsh, Git and `binary-sign-tool`.
* Runtime inputs are tracked under the upstream `deps` layout, including
  V8 13.6.233.17-node.66, ICU 78.3, OpenSSL 3.5.10, libuv 1.52.1,
  SQLite 3.54.1, Zstandard 1.6.0 and undici 7.30.4. The upstream `LICENSE`
  covers bundled components; their source notices remain in `deps`.
* The source and runtime archives are checksummed separately in `SHA256SUMS`.
  The package includes npm/npx 11.21.3, Corepack 0.37.0, node-gyp 12.4.0,
  development headers and the extension compiler wrappers.

The upstream OpenSSL ARM64 GYP rules select the same assembly sources for
Linux and OpenHarmony. The vendored `buildinf.h` prints the generator's
`linux-aarch64` and GCC metadata. The native ELF compiler comment instead
identifies OHOS Clang and LLD. The executable only requires `libc.so` at
load time; the time service is queried dynamically when `TZ` is unset.

The release build ran all 4,344 Ninja steps in a new private directory.
It built, signed and ran Torque, the ICU tools, V8 `mksnapshot`, `node_js2c`
and `node_mksnapshot` natively. The AArch64 executable has a `.codesign`
section. Its SHA-256 after signing, before packaging, is
`8ce7e6af2e576e0a2c7db7e7f05acef53c3bf772b911252ae87891c41b89e298`.
The archive checksum is different from the executable checksum. Self-signing
does not imply reproducible signatures across devices or builds.

## Integration results

* The default Node.js runner collected 5,717 cases, excluded 11 per its
  status rules and reported 5,706 successful cases. Four retain upstream
  flaky annotations. The separate addon, N-API, embedding and SQLite pass
  reported 207 successes; C++ tests passed 260/260, Python tools 5/5.
* The upstream ESLint run with zero warnings, Markdown checks, C++ lint
  and include-order checks passed. The test tools use the dependencies in
  the upstream lockfiles, not additional runtime dependencies.
* All seven targeted V8 mjsunit regressions passed, covering JSON
  stringification and garbage collection, Maglev and Turboshaft.
* All 12 runtime checks passed. Additional terminal checks exercised Ctrl-C
  in the REPL and Chinese output. The native system time zone matched
  `Asia/Shanghai`; overrides for `UTC` and `America/New_York` also matched.
* Release and Debug N-API modules returned 42. A module dependent on a sibling
  shared library still loaded after moving both files to a separate directory
  containing spaces and cleaning the build tree. A signing failure stopped
  the build before an unsigned module could be installed.
* An isolated oo installation retained 24.21.0 as active with `--no-switch`.
  All four versioned commands and the new npm prefix were checked. Switching
  worked both ways and uninstalling removed all links. npm fetched
  `is-number@7.0.0` and `semver@7.7.3` from the registry; the latter also
  ran and uninstalled in an isolated global prefix. This preflight uses a
  local candidate, not an already published package.

## Behavior and limitations

* The public HarmonyOS TimeService supplies the system IANA identifier when
  available. This avoids interpreting China's CST abbreviation as US Central
  time. Explicit `TZ` values still take precedence. No device setting changes.
* When the application UID has no passwd entry and the current-user mount is
  accessible, libuv reports the numeric UID as the account name and an empty
  login shell. `os.homedir()` honors an explicit `HOME`. No other user's
  account is synthesized.
* Socket file descriptors can fail `statx` with `EBADF` even when valid.
  The port retries just that descriptor with `fstat`. This preserves invalid
  descriptor errors and allows WASI to inspect child standard streams.
  An EOF check for stream polling does not consume unread data or mistake an
  empty datagram for a disconnect.
* The shared user mount does not provide normal Unix file modes. Use the
  application-private cache for builds and `TMPDIR` for scratch directories.
  Hard links were rejected even in the tested private directory. No copy or
  symbolic link is substituted by `fs.link()`. Test fixtures probe actual
  support, check the denial, and omit only the WASI program requiring a
  successful hard link. The symlink traversal and loop tests still run.
* An extension depending on symbols exported by a dynamically loaded peer
  can require `-Wl,-z,global` on that provider as well as `RTLD_GLOBAL`.
  Like other non-glibc builds, an addon may stay mapped across worker exits.
  The default Ninja generator builds and resolves sibling shared libraries.
* The terminal lacks a standalone `stty`. During tests only, a read-only
  helper uses `termios` to inspect echo and newline flags. The test runner
  reaps its own orphaned children and uses the system `id` and `mkfifo`.
  Signal reset tests use `SIGUSR2` because the system retains `SIGABRT`
  handlers. IPv6 loopback is available even when localhost resolves only
  to IPv4. Local proxy fixtures set their own environment. Real network
  acceptance uses the configured local SOCKS5 proxy with TLS verification.

## Reproduction

See `tools/ohos/README.md` in the source tree. The build script exports a Git
commit, including file modes. For the source tarball, extract it on a private
file system first and initialize a local Git repository there. Include the
vendored dependencies and ignored test fixtures with `git add -f .` before
committing this fresh extraction. No existing checkout or credentials are
needed to compile from that snapshot. Runtime checks
cover actual optimized execution, WebAssembly in workers, SQLite and Zstandard,
PTY interaction, permission failures, IDNA joiners, TLS and the npm registry.
The default test selection follows upstream `tools/test.py`, with native
extension, embedding and SQLite suites in a separate pass. This does not
claim every optional internet, stress, performance or platform-specific job.
