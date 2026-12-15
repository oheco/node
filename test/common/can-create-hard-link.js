'use strict';

const fs = require('fs');
const path = require('path');

// Some OpenHarmony application filesystems deny link() even for owned files.
// Probe the test's own directory, separately from the operation under test.
module.exports = function canCreateHardLink(dir) {
  if (process.platform !== 'openharmony') return true;

  const src = path.join(dir, '.hard-link-source');
  const dst = path.join(dir, '.hard-link-target');
  fs.writeFileSync(src, '', { flag: 'wx' });
  try {
    fs.linkSync(src, dst);
  } catch (err) {
    if (err.syscall === 'link' && err.code === 'EACCES') return false;
    throw err;
  } finally {
    fs.unlinkSync(src);
  }
  fs.unlinkSync(dst);
  return true;
};
