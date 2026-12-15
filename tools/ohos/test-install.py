"""Check real npm transfers in a disposable prefix or install via oo's public index."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--bin', type=Path, help='bin directory of the extracted candidate')
    mode.add_argument('--candidate', type=Path,
                      help='exercise oo on a local archive with an isolated, temporary index')
    mode.add_argument('--official', action='store_true', help='exercise the published oo release')
    args = parser.parse_args()
    if not os.path.isabs(os.environ.get('TMPDIR', '')):
        parser.error('set TMPDIR to private storage')
    with tempfile.TemporaryDirectory(prefix='node-install-', dir=os.environ['TMPDIR']) as work:
        check(args, Path(work))


def stage_candidate(store, archive, version):
    # This fixture is private to the disposable oo root. Never publish it or
    # reuse it for the --official test, which must download the actual release.
    index = store / 'index/index.json'
    catalog = json.loads(index.read_bytes())
    package = next(p for p in catalog['packages'] if p['name'] == 'nodejs')
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    cached = store / 'cache/downloads' / f'{digest}.tar.gz'
    cached.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(archive, cached)
    commands = ['node', 'npm', 'npx', 'corepack']
    artifact = {
        'url': 'https://candidate.invalid/' + archive.name,
        'size': archive.stat().st_size, 'sha256': digest, 'format': 'tar.gz',
        'strip_components': 1, 'launchers': commands,
        'binaries': {name: 'bin/' + name for name in commands},
    }
    package['versions'] = [v for v in package['versions'] if v['version'] != version]
    package['versions'].insert(0, {
        'version': version, 'upstream_version': '24.24.0',
        'artifacts': {'ohos-arm64': artifact},
    })
    package['latest']['ohos-arm64'] = version
    index.write_text(json.dumps(catalog))
    print('Local candidate fixture only:', digest, flush=True)


def check(args, root):
    prefix = root / 'global commands'
    store = root / 'oo root'
    project = root / 'local project'
    project.mkdir()
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TMPDIR=str(root),
               XDG_CACHE_HOME=str(root / 'cache'), XDG_CONFIG_HOME=str(root / 'config'),
               OHECO_ROOT=str(store), OHECO_NO_AUTO_UPDATE='1',
               HTTPS_PROXY='socks5://127.0.0.1:10808', HTTP_PROXY='socks5://127.0.0.1:10808',
               npm_config_registry='https://registry.npmjs.org/',
               npm_config_https_proxy='socks5h://127.0.0.1:10808',
               npm_config_cache=str(root / 'npm-cache'), npm_config_audit='false',
               npm_config_ignore_scripts='true', npm_config_fund='false',
               npm_config_update_notifier='false', COREPACK_ENABLE_NETWORK='0')

    def run(*cmd, expect=None):
        print('+', *cmd, flush=True)
        result = subprocess.check_output(cmd, env=env, cwd=project, text=True, timeout=360).strip()
        if expect is not None and result != expect:
            raise RuntimeError(f'{cmd}: expected {expect!r}, got {result!r}')
        if result:
            print(result, flush=True)
        return result

    old, new = '24.21.0-ohos.1', '24.24.0-ohos.1'
    if args.official or args.candidate:
        oo = shutil.which('oo')
        if not oo:
            raise RuntimeError('oo not found')
        run(oo, 'update')
        run(oo, 'install', f'nodejs@{old}', '-y')
        if args.candidate:
            stage_candidate(store, args.candidate.resolve(strict=True), new)
        binary = store / 'bin'
        env['PATH'] = str(binary) + ':' + env['PATH']
        run(oo, 'install', 'nodejs', '--no-switch', '-y')
        run(binary / 'node', '--version', expect='v24.21.0')
        run(binary / 'npm', '--version', expect='11.19.0')
        for cmd, version in [('node', 'v24.24.0'), ('npm', '11.21.3'),
                             ('npx', '11.21.3'), ('corepack', '0.37.0')]:
            run(binary / f'{cmd}@{new}', '--version', expect=version)
        run(binary / f'npm@{new}', 'prefix', '-g', expect=str(store / 'packages/nodejs' / new))
        run(oo, 'switch', 'nodejs', new)
    else:
        binary = args.bin.resolve(strict=True)
        env['PATH'] = str(binary) + ':' + env['PATH']
    node, npm = binary / 'node', binary / 'npm'
    run(node, '-p', '[process.version,process.platform,process.arch].join("/")',
        expect='v24.24.0/openharmony/arm64')
    run(npm, '--version', expect='11.21.3')
    run(npm, 'install', '--no-save', '--no-package-lock', 'is-number@7.0.0')
    run(node, '-p', 'require("is-number")(42)', expect='true')
    run(npm, 'install', '--global', '--prefix', prefix, 'semver@7.7.3')
    run(prefix / 'bin/semver', '-r', '^24.22.3 || >=26.13.1', '24.21.0', '24.24.0', expect='24.24.0')
    run(npm, 'uninstall', '--global', '--prefix', prefix, 'semver')
    if os.path.lexists(prefix / 'bin/semver'):
        raise RuntimeError('npm uninstall left a command behind')
    if args.official or args.candidate:
        run(oo, 'switch', 'nodejs', old)
        run(node, '--version', expect='v24.21.0')
        run(npm, '--version', expect='11.19.0')
        run(binary / f'node@{new}', '--version', expect='v24.24.0')
        run(oo, 'switch', 'nodejs', new)
        run(node, '--version', expect='v24.24.0')
        run(oo, 'remove', 'nodejs', '--all', '-y')
        for name in ('node', 'npm', 'npx', 'corepack'):
            for suffix in ('', '@' + old, '@' + new):
                if os.path.lexists(binary / (name + suffix)):
                    raise RuntimeError(f'oo left {name}{suffix} installed')
    print('PASS: published catalog and registry' if args.official else 'PASS: candidate and registry')


if __name__ == '__main__':
    main()
