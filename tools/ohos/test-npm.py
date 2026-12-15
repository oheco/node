"""Offline relocation and N-API checks, using a fresh temporary prefix and HOME."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

import package


def preflight(node, work):
    # Never label the previous installed runtime or its headers as 24.24.0.
    # Exercise the new distribution scripts using a disposable test archive.
    source = node.resolve(strict=True).parent.parent
    build = work / 'preflight-input'
    (build / 'out/Release').mkdir(parents=True)
    (build / 'out/Release/node').symlink_to(source / 'bin/node')
    (build / 'config.gypi').symlink_to(source / 'include/node/config.gypi')
    prefix = work / 'preflight-only'
    package.stage(build, prefix)
    (prefix / 'include').rename(work / 'unused-target-headers')
    shutil.copytree(source / 'include', prefix / 'include')
    archive = work / 'preflight-only.tar.gz'
    package.archive(prefix, archive)
    return archive


def check(prefix, version, work):
    node = prefix / 'bin/node'
    modules = prefix / 'lib/node_modules'
    aliases = work / 'commands'
    aliases.mkdir()
    # A launcher which trusts the user's PATH would reach this failing node.
    (aliases / 'node').write_text('#!/usr/bin/zsh -f\nexit 97\n')
    (aliases / 'node').chmod(0o755)
    project = work / 'native project'
    project.mkdir()
    env = dict(PATH=f'{aliases}:{os.environ["PATH"]}', HOME=str(work), TMPDIR=str(work),
               XDG_CONFIG_HOME=str(work / 'config'), XDG_CACHE_HOME=str(work / 'cache'),
               COREPACK_HOME=str(work / 'corepack'), COREPACK_ENABLE_NETWORK='0',
               NODEJS_ORG_MIRROR=(work / 'absent-headers').as_uri() + '/',
               npm_config_offline='true', npm_config_audit='false', npm_config_fund='false',
               npm_config_update_notifier='false', npm_config_cache=str(work / 'npm-cache'),
               PYTHONDONTWRITEBYTECODE='1')

    def run(*args, expected=None):
        value = subprocess.check_output(args, cwd=project, env=env, text=True, timeout=120).strip()
        if expected is not None and value != str(expected):
            raise RuntimeError(f'{args}: expected {expected!r}, got {value!r}')
        return value

    run(node, '-p', '[process.versions.node, process.platform, process.arch].join("/")',
        expected=f'{version}/openharmony/arm64')
    for tool in ('npm', 'npx', 'corepack'):
        metadata = modules / ('corepack' if tool == 'corepack' else 'npm') / 'package.json'
        tool_version = json.loads(metadata.read_text())['version']
        alias = aliases / f'{tool}@{version}-ohos.1'
        alias.symlink_to(prefix / 'bin' / tool)
        run(alias, '--version', expected=tool_version)
        print(f'{alias.name}: {tool_version}', flush=True)
    npm = prefix / 'bin/npm'
    run(npm, 'prefix', '-g', expected=prefix)
    run(prefix / 'bin/npx', '--offline', '-c', 'node -p process.execPath', expected=node)

    (project / 'package.json').write_text(json.dumps({
        'name': 'ohos-napi-check', 'version': '1.0.0', 'private': True,
        'scripts': {'runtime': 'node -p process.execPath'},
    }))
    run(npm, '--silent', 'run', 'runtime', expected=node)
    (project / 'binding.gyp').write_text(json.dumps({
        'targets': [{'target_name': 'probe', 'sources': ['entry.c', 'value.cc'],
                     'conditions': [['OS=="openharmony"', {'defines': ['GYP_OHOS']}]]}],
    }))
    (project / 'entry.c').write_text('''#include <node_api.h>
#ifndef GYP_OHOS
#error wrong gyp target
#endif
int answer(void);
NAPI_MODULE_INIT() {
  napi_value value;
  return napi_create_int32(env, answer(), &value) == napi_ok ? value : NULL;
}
''')
    (project / 'value.cc').write_text('''#include <string>
extern "C" int answer() {
  static thread_local int start = 40;
  return start + std::to_string(start).size();
}
''')
    # No install script: npm must discover binding.gyp and invoke its bundled gyp.
    run(npm, 'rebuild', '--offline', '--foreground-scripts')
    config = (project / 'build/config.gypi').read_text().split('\n', 1)[1]
    if json.loads(config)['variables']['nodedir'] != str(prefix):
        raise RuntimeError('node-gyp did not select the relocated development tree')
    run(node, '-p', 'require("./build/Release/probe.node")', expected='42')
    # Separate invocations must also work and honor an explicit header root.
    headers = work / 'explicit headers'
    headers.mkdir()
    (headers / 'include').symlink_to(prefix / 'include')
    gyp = prefix / package.GYP / 'bin/node-gyp.js'
    run(node, gyp, 'clean', 'configure', '--debug', f'--nodedir={headers}')
    config = (project / 'build/config.gypi').read_text().split('\n', 1)[1]
    if json.loads(config)['variables']['nodedir'] != str(headers):
        raise RuntimeError('explicit --nodedir was ignored')
    run(node, gyp, 'build', '--debug', '--jobs=2')
    run(node, '-p', 'require("./build/Debug/probe.node")', expected='42')
    print('N-API: npm rebuild and separate configure/build passed', flush=True)

    # A shared dependency must remain discoverable without a build-tree path.
    (project / 'binding.gyp').write_text(json.dumps({
        'targets': [
            {'target_name': 'answer', 'type': 'shared_library', 'product_prefix': '',
             'product_extension': 'so', 'sources': ['value.cc']},
            {'target_name': 'probe', 'sources': ['entry.c'], 'defines': ['GYP_OHOS'],
             'dependencies': ['answer']},
        ],
    }))
    run(node, gyp, 'rebuild', '--jobs=2')
    deployed = work / 'relocated addon'
    deployed.mkdir()
    for file in ('answer.so', 'probe.node'):
        shutil.copy2(project / 'build/Release' / file, deployed / file)
    run(node, gyp, 'clean')
    run(node, '-p', 'require(process.argv[1])', deployed / 'probe.node', expected='42')
    print('N-API: sibling shared library loaded after removing the build tree', flush=True)

    # A failed signer must never publish an unsigned module.
    signer = aliases / 'binary-sign-tool'
    signer.write_text('#!/usr/bin/zsh -f\nprint -ru2 -- signer-failed-as-requested\nexit 98\n')
    signer.chmod(0o755)
    failed = subprocess.run([node, gyp, 'rebuild'], cwd=project, env=env, timeout=120,
                            capture_output=True, text=True)
    if (failed.returncode == 0 or 'signer-failed-as-requested' not in failed.stdout + failed.stderr
            or (project / 'build/Release/probe.node').exists()):
        raise RuntimeError(f'unexpected signing failure behavior: {failed}')
    print('N-API: injected signing failure stopped the build before publication', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--archive', type=Path, help='release archive to verify')
    group.add_argument('--preflight', type=Path, metavar='NODE',
                       help='only exercise packaging and the new npm with an installed 24.21.0 runtime')
    args = parser.parse_args()
    root = os.environ.get('TMPDIR', '')
    if not os.path.isabs(root):
        parser.error('set TMPDIR to private writable temporary storage')
    with tempfile.TemporaryDirectory(prefix='node-npm-', dir=root) as temporary:
        work = Path(temporary)
        if args.preflight:
            print('Preflight only: 24.21.0 runtime and headers, NOT release acceptance.', flush=True)
            archive = preflight(args.preflight, work)
            name, version = 'preflight-only', '24.21.0'
        else:
            archive = args.archive
            name, version = package.NAME, package.VERSION
        relocated = work / 'relocated prefix'
        with tarfile.open(archive, 'r:gz') as tar:
            tar.extractall(relocated, filter='data')
        if list(relocated.iterdir()) != [relocated / name]:
            raise RuntimeError(f'expected exactly one package root: {name}')
        check(relocated / name, version, work)


if __name__ == '__main__':
    main()
