"""Run the stock test harness and native fixtures without a Make dependency."""

import argparse
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def prepare_examples(build, work, node, run):
    # The upstream generator expects test/addons to contain no numbered dirs.
    # Generate separately to allow repeat runs without deleting earlier inputs.
    root = Path(work) / 'examples'
    tools = root / 'tools/doc'
    tools.mkdir(parents=True)
    (root / 'doc').symlink_to(build / 'doc', target_is_directory=True)
    (tools / 'node_modules').symlink_to(build / 'tools/doc/node_modules', target_is_directory=True)
    generator = tools / 'addon-verify.mjs'
    shutil.copyfile(build / 'tools/doc/addon-verify.mjs', generator)
    fixtures = root / 'test/addons'
    fixtures.mkdir(parents=True)
    run('doc-fixtures', node, generator)
    for example in fixtures.iterdir():
        target = build / 'test/addons' / example.name
        if not target.exists():
            shutil.copytree(example, target)
        elif target.is_symlink() or any((target / f.name).read_bytes() != f.read_bytes()
                                        for f in example.iterdir()):
            raise RuntimeError(f'generated example changed, use a fresh build tree: {target}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path, help='configured private source tree with out/Release/node')
    parser.add_argument('logs', type=Path, help='new directory for per-suite logs')
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--only', choices=['prepare', 'cctest', 'default', 'native', 'tools'])
    args = parser.parse_args()
    build = args.build.resolve()
    if not build.is_relative_to(Path(os.environ['XDG_CACHE_HOME']).resolve()):
        parser.error('test only in an isolated source tree under XDG_CACHE_HOME')
    if args.jobs < 1:
        parser.error('jobs must be positive')
    release = build / 'out/Release'
    node = release / 'node'
    if not node.is_file():
        parser.error('build the candidate first')
    logs = args.logs.resolve()
    logs.mkdir(parents=True, mode=0o700)
    outcomes = {}
    # The terminal's supervisor doesn't promptly reap orphaned cluster workers.
    # Adopt only this harness's descendants, so kill(pid, 0) sees real exits.
    pr_set_child_subreaper = 36
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(pr_set_child_subreaper, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), 'PR_SET_CHILD_SUBREAPER')
    with tempfile.TemporaryDirectory(prefix='nt-', dir=os.environ['TMPDIR']) as work:
        # Upstream's offline client-proxy fixtures set their own loopback
        # proxies and test the absence of other proxy variables. The internet
        # suite is not in 'default'; the registry checks run separately.
        path = f'{release}:{os.environ["PATH"]}:/bin'
        if not shutil.which('stty', path=path):
            helper = Path(work) / 'bin/stty'
            helper.parent.mkdir()
            shutil.copyfile(Path(__file__).with_name('test-stty.py'), helper)
            helper.chmod(0o700)
            path = f'{path}:{helper.parent}'
        env = dict(PATH=path, HOME=work, TMPDIR=work,
                   XDG_CONFIG_HOME=work, XDG_CACHE_HOME=work, NODE_TEST_DIR=work,
                   LANG='C.UTF-8', PYTHONDONTWRITEBYTECODE='1', PYTHON_CPU_COUNT=str(args.jobs),
                   CC=str(build / 'tools/ohos/clang'), CXX=str(build / 'tools/ohos/clang++'),
                   AR='llvm-ar', NM='llvm-nm', RANLIB='llvm-ranlib', JOBS='1',
                   npm_config_offline='true', COREPACK_ENABLE_NETWORK='0')
        identity = subprocess.check_output([node, '-p',
            '[process.version, process.platform, process.arch].join("/")'], env=env, cwd=work, text=True)
        if identity.strip() != 'v24.24.0/openharmony/arm64':
            parser.error('incorrect runtime: ' + identity)

        def run(name, *cmd):
            print('Starting', name, flush=True)
            with (logs / (name + '.log')).open('xb') as log:
                with subprocess.Popen(cmd, cwd=build, env=env, stdout=log,
                                      stderr=subprocess.STDOUT) as result:
                    while True:
                        pid, status = os.wait()
                        if pid == result.pid:
                            result.returncode = os.waitstatus_to_exitcode(status)
                            break
            outcomes[name] = result.returncode
            print(name, result.returncode, flush=True)
            (logs / 'results.json').write_text(json.dumps(outcomes, indent=2) + '\n')

        if args.only in (None, 'prepare'):
            run('test-binaries', 'ninja', '-C', 'out/Release', '-j', str(args.jobs),
                'cctest', 'embedtest')
            headers = release / 'addons_headers'
            run('headers', sys.executable, 'tools/install.py', 'install', '--headers-only',
                '--dest-dir', headers, '--prefix', '/')
            prepare_examples(build, work, node, run)
            for suite in ('addons', 'js-native-api', 'node-api', 'sqlite'):
                run('build-' + suite, sys.executable, 'tools/build_addons.py', '--loglevel=warn',
                    '--headers-dir', headers, build / 'test' / suite)
        if args.only in (None, 'tools'):
            run('tools', sys.executable, '-m', 'unittest', 'discover', '-s', './test/tools')
        if args.only in (None, 'cctest'):
            if (release / 'cctest').is_file():
                run('cctest', release / 'cctest')
            else:
                outcomes['cctest'] = 'missing binary'
        command = [sys.executable, '-u', 'tools/test.py', '--mode=release', '-j', str(args.jobs),
                   '-p', 'tap', '--report', '--no-store-unexpected-output']
        if args.only in (None, 'default'):
            run('default', *command, 'default')
        if args.only in (None, 'native'):
            run('native', *command, 'addons', 'js-native-api', 'node-api', 'embedding', 'sqlite')
    (logs / 'results.json').write_text(json.dumps(outcomes, indent=2) + '\n')
    return int(any(outcomes.values()))


if __name__ == '__main__':
    sys.exit(main())
