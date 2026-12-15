"""Package the signed HarmonyOS ARM64 executable and its matching development files."""

import argparse
import gzip
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile


SOURCE = Path(__file__).resolve().parents[2]
TOOLS = SOURCE / 'tools/ohos'
VERSION = '24.24.0'
NAME = f'node-v{VERSION}-ohos.1-arm64'
GYP = Path('lib/node_modules/npm/node_modules/node-gyp')


def sha256(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def stage(build, prefix):
    # install.py uses cwd for the npm/corepack walk. Only the binary and the
    # generated config come from the separate, configured private build tree.
    node = build / 'out/Release/node'
    subprocess.run([sys.executable, '-B', 'tools/install.py', 'install', '--silent',
                    '--dest-dir', prefix, '--prefix=', '--build-dir', node.parent,
                    '--config-gypi-path', build / 'config.gypi'], cwd=SOURCE, check=True)
    if sha256(prefix / 'bin/node') != sha256(node):
        raise RuntimeError('staging changed the signed Node binary')
    for header in ['node.h', 'node_api.h', 'js_native_api.h', 'node_version.h', 'v8.h',
                   'uv.h', 'openssl/ssl.h', 'zlib.h', 'common.gypi', 'config.gypi']:
        if not (prefix / 'include/node' / header).is_file():
            raise RuntimeError(f'missing development file: {header}')
    for name in ['npm', 'npx', 'corepack']:
        link = prefix / 'bin' / name
        if not link.is_symlink() or not link.is_file():
            raise RuntimeError(f'missing upstream {name} entry')
        link.unlink()
        shutil.copyfile(TOOLS / 'dist/cli.zsh', link)
    compilers = prefix / GYP / 'ohos'
    compilers.mkdir()
    for name in ['clang', 'clang++']:
        shutil.copyfile(TOOLS / name, compilers / name)
    shutil.copyfile(SOURCE / 'LICENSE', prefix / 'LICENSE')
    for doc in ['README.md', 'VALIDATION.md']:
        if (TOOLS / doc).is_file():
            shutil.copyfile(TOOLS / doc, prefix / doc)


def archive(prefix, target):
    # Source trees on hmdfs cannot express executable mode. Restore it for
    # launchers, including npm's nested node-gyp lifecycle shim.
    def metadata(info):
        path = Path(info.name)
        if '__pycache__' in path.parts or path.suffix in ('.pyc', '.pyo'):
            return None
        if not (info.isdir() or info.isfile()):
            raise ValueError(f'unexpected non-regular entry: {info.name}')
        executable = info.isdir() or info.name == f'{prefix.name}/bin/node'
        if info.isfile() and not executable:
            with (prefix.parent / path).open('rb') as stream:
                executable = stream.read(2) == b'#!'
        info.mode = 0o755 if executable else 0o644
        info.uid = info.gid = info.mtime = 0
        info.uname = info.gname = ''
        return info

    with target.open('xb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w|', format=tarfile.PAX_FORMAT) as tar:
            tar.add(prefix, arcname=prefix.name, filter=metadata)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-root', type=Path, required=True,
                        help='private build tree with config.gypi and signed out/Release/node')
    parser.add_argument('--output', type=Path, required=True, help='output directory')
    args = parser.parse_args()
    build = args.build_root.resolve()
    node = build / 'out/Release/node'
    temp = os.environ.get('TMPDIR', '')
    if not os.path.isabs(temp):
        parser.error('set TMPDIR to private writable temporary storage')
    if not (build / 'config.gypi').is_file() or not node.is_file() or not os.access(node, os.X_OK):
        parser.error('expected config.gypi and executable out/Release/node in --build-root')
    target = args.output.resolve() / f'{NAME}.tar.gz'
    if target.exists():
        parser.error(f'refusing to overwrite {target}')
    with tempfile.TemporaryDirectory(prefix='node-pkg-', dir=temp) as work:
        private = Path(work)
        identity = subprocess.check_output(
            [node, '-p', '[process.versions.node, process.platform, process.arch].join("/")'],
            text=True, cwd=work, env=dict(HOME=work, TMPDIR=work, PATH=os.environ['PATH']))
        if identity.strip() != f'{VERSION}/openharmony/arm64':
            parser.error(f'unexpected runtime: {identity.strip()}')
        prefix = private / NAME
        stage(build, prefix)
        packed = private / target.name
        archive(prefix, packed)
        target.parent.mkdir(parents=True, exist_ok=True)
        with packed.open('rb') as src, target.open('xb') as dest:
            shutil.copyfileobj(src, dest)
        print(f'{sha256(target)}  {target.name}')


if __name__ == '__main__':
    main()
