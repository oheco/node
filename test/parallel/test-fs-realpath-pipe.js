'use strict';

const common = require('../common');

if (common.isWindows || common.isAIX || common.isIBMi)
  common.skip(`No /dev/stdin on ${process.platform}.`);

const assert = require('assert');

const { execFileSync, spawnSync } = require('child_process');
const fs = require('fs');

let stdin = 'pipe';
if (process.platform === 'openharmony') {
  // /proc/self/fd/0 cannot be stat'ed for anonymous sockets on OpenHarmony.
  const tmpdir = require('../common/tmpdir');
  tmpdir.refresh();
  const fifo = tmpdir.resolve('stdin');
  execFileSync('mkfifo', [fifo]);
  stdin = fs.openSync(fifo, fs.constants.O_RDWR | fs.constants.O_NONBLOCK);
}

for (const code of [
  `require('fs').realpath('/dev/stdin', (err, resolvedPath) => {
    if (err) {
      console.error(err);
      process.exit(1);
    }
    if (resolvedPath) {
      process.exit(2);
    }
  });`,
  `try {
    if (require('fs').realpathSync('/dev/stdin')) {
      process.exit(2);
    }
  } catch (e) {
    console.error(e);
    process.exit(1);
  }`,
]) {
  const child = spawnSync(process.execPath, ['-e', code], {
    stdio: stdin === 'pipe' ? 'pipe' : [stdin, 'pipe', 'pipe']
  });
  if (child.status !== 2) {
    console.log(code);
    console.log(child.stderr.toString());
  }
  assert.strictEqual(child.status, 2);
}

if (stdin !== 'pipe') fs.closeSync(stdin);
