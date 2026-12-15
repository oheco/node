"""Run V8 regression files as scripts in fresh processes using the ported Node."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


CASES = (
    'json-stringify-typedarray.js',
    'regress/regress-json-stringify-gc.js',
    'maglev/eager-deopt-in-inline.js',
    'maglev/escape-loop-inline-call.js',
    'turboshaft/string-escape-analysis-exponential-state.js',
    'turboshaft/string-escape-analysis-rematerialize-for-arguments-1.js',
    'turboshaft/string-escape-analysis-rematerialize-for-arguments-2.js',
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('node', type=Path)
    args = parser.parse_args()
    node = args.node.resolve(strict=True)
    suite = Path(__file__).resolve().parents[2] / 'deps/v8/test/mjsunit'
    with tempfile.TemporaryDirectory(prefix='node-v8-', dir=os.environ['TMPDIR']) as work:
        env = dict(HOME=work, TMPDIR=work, LANG='C.UTF-8')
        identity = subprocess.check_output([node, '-p',
            '[process.version, process.platform, process.arch].join("/")'], env=env, cwd=work, text=True)
        print('Testing', identity.strip(), flush=True)
        for case in CASES:
            source = suite / case
            flags = [flag for line in re.findall(r'^// Flags: (.*)$', source.read_text(), re.M)
                     for flag in line.split()]
            loader = '''
              const { runInThisContext } = require('node:vm');
              const { readFileSync } = require('node:fs');
              for (const filename of process.argv.slice(1))
                runInThisContext(readFileSync(filename, 'utf8'), { filename });
            '''
            subprocess.run([node, *flags, '-e', loader, suite / 'mjsunit.js', source],
                           check=True, env=env, cwd=work, timeout=90)
            print('PASS', case, flush=True)


if __name__ == '__main__':
    main()
