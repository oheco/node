"""Build the checked-in sources natively in an empty private cache directory."""

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='new build directory under XDG_CACHE_HOME')
    parser.add_argument('-j', '--jobs', type=int, default=4)
    args = parser.parse_args()
    if sys.platform != 'ohos' or platform.machine() != 'aarch64':
        parser.error('run on HarmonyOS ARM64 with native Python')
    root = Path(__file__).resolve().parents[2]
    build = args.directory.resolve()
    cache = Path(os.environ['XDG_CACHE_HOME']).resolve()
    if not build.is_relative_to(cache) or build.exists() or args.jobs < 1:
        parser.error('specify a fresh cache directory and a positive job count')
    if any(c.isspace() for c in str(build)):
        parser.error('GYP compiler command paths require a space-free build directory')
    for tool in ('git', 'ninja', 'clang', 'clang++', 'llvm-ar', 'llvm-nm',
                 'llvm-ranlib', 'llvm-objcopy', 'binary-sign-tool'):
        if not shutil.which(tool):
            parser.error(f'{tool} is missing; check the SDK LLVM tools PATH')
    git = ['git', '-C', str(root)]
    if subprocess.check_output(git + ['status', '--porcelain', '-uno']):
        parser.error('commit tracked changes first: the build exports only HEAD')
    commit = subprocess.check_output(git + ['rev-parse', 'HEAD'], text=True).strip()
    build.mkdir(parents=True, mode=0o700)
    # Staging from Git preserves executable bits and symlinks even on hmdfs.
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', PYTHONDONTWRITEBYTECODE='1')
    with tempfile.TemporaryDirectory(dir=env['TMPDIR'], prefix='node-build-') as tmp:
        env.update(TMPDIR=tmp, GIT_INDEX_FILE=str(Path(tmp) / 'index'))
        subprocess.run(git + ['read-tree', commit], env=env, check=True)
        subprocess.run(git + ['checkout-index', '--all', '--prefix=' + str(build) + '/'],
                       env=env, check=True)
        del env['GIT_INDEX_FILE']
        env.update(CC=str(build / 'tools/ohos/clang'), CXX=str(build / 'tools/ohos/clang++'),
                   AR='llvm-ar', NM='llvm-nm', RANLIB='llvm-ranlib')
        print(f'Building {commit} in {build}', flush=True)
        subprocess.run([sys.executable, 'configure.py', '--ninja', '--with-intl=full-icu'],
                       env=env, cwd=build, check=True)
        subprocess.run(['ninja', '-C', 'out/Release', '-j', str(args.jobs), 'node'],
                       env=env, cwd=build, check=True)
        node = build / 'out/Release/node'
        info = json.loads(subprocess.check_output([node, '-p',
            'JSON.stringify({platform:process.platform,arch:process.arch,versions:process.versions})'],
            env=env, cwd=build))
        if (info['platform'], info['arch'], info['versions']['node']) != ('openharmony', 'arm64', '24.24.0'):
            raise RuntimeError(f'unexpected runtime: {info}')
        (build / 'ohos-build.json').write_text(json.dumps(dict(commit=commit, **info), indent=2) + '\n')


if __name__ == '__main__':
    main()
