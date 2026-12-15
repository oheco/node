'use strict'

const common = require('../../common');
const canCreateHardLink = require('../../common/can-create-hard-link');

const assert = require('assert');
const fs = require('fs');
const path = require('path');

const readOnlyFolder = process.env.READONLYFOLDER;
const readWriteFolder = process.env.READWRITEFOLDER;
const writeOnlyFolder = process.env.WRITEONLYFOLDER;

{
  assert.ok(!process.permission.has('fs.write', readOnlyFolder));
  assert.ok(!process.permission.has('fs.read', writeOnlyFolder));
  assert.ok(process.permission.has('fs.write', readWriteFolder));

  assert.ok(process.permission.has('fs.write', writeOnlyFolder));
  assert.ok(process.permission.has('fs.read', readOnlyFolder));
  assert.ok(process.permission.has('fs.read', readWriteFolder));
}

{
  // App won't be able to symlink from a readOnlyFolder
  assert.throws(() => {
    fs.symlinkSync(path.join(readOnlyFolder, 'file'), path.join(readWriteFolder, 'link-to-read-only'), 'file');
  }, common.expectsError({
    code: 'ERR_ACCESS_DENIED',
    message: 'fs.symlink API requires full fs.read and fs.write permissions.',
  }));
  assert.throws(() => {
    fs.linkSync(path.join(readOnlyFolder, 'file'), path.join(readWriteFolder, 'link-to-read-only'));
  }, common.expectsError({
    code: 'ERR_ACCESS_DENIED',
    permission: 'FileSystemWrite',
    resource: path.toNamespacedPath(path.join(readOnlyFolder, 'file')),
  }));

  const canLink = canCreateHardLink(readWriteFolder);
  const target = path.join(writeOnlyFolder, 'link-to-read-write2');
  fs.link(path.join(readWriteFolder, 'file'), target, (err) => {
    if (canLink) {
      assert.ifError(err);
    } else {
      // The permission model allowed link(), but the filesystem rejected it.
      assert.strictEqual(err.code, 'EACCES');
      assert.strictEqual(err.syscall, 'link');
      fs.writeFileSync(target, '', { flag: 'wx' });
    }
    // The target remains write-only in either case.
    fs.readFile(target, common.expectsError({
      code: 'ERR_ACCESS_DENIED',
      permission: 'FileSystemRead',
    }));

    fs.writeFile(target, 'some content', common.mustSucceed());
  });

  // App won't be able to symlink to a readOnlyFolder
  assert.throws(() => {
    fs.symlinkSync(path.join(readWriteFolder, 'file'), path.join(readOnlyFolder, 'link-to-read-only'), 'file');
  }, common.expectsError({
    code: 'ERR_ACCESS_DENIED',
    message: 'fs.symlink API requires full fs.read and fs.write permissions.',
  }));
  assert.throws(() => {
    fs.linkSync(path.join(readWriteFolder, 'file'), path.join(readOnlyFolder, 'link-to-read-only'));
  }, common.expectsError({
    code: 'ERR_ACCESS_DENIED',
    permission: 'FileSystemWrite',
    resource: path.toNamespacedPath(path.join(readOnlyFolder, 'link-to-read-only')),
  }));
}