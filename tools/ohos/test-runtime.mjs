// Invoke through test-runtime.py: it provides an empty private working directory.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { generateKeyPairSync, sign, verify, webcrypto } from 'node:crypto';
import { once } from 'node:events';
import { chmodSync, statSync, writeFileSync } from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import { DatabaseSync } from 'node:sqlite';
import { test } from 'node:test';
import tls from 'node:tls';
import { pathToFileURL } from 'node:url';
import { Worker } from 'node:worker_threads';
import { zstdCompressSync, zstdDecompressSync } from 'node:zlib';

const target = process.argv[2];
assert.ok(['v24.24.0', 'v24.21.0'].includes(target), 'use test-runtime.py');
assert.strictEqual(process.version, target);
assert.strictEqual(process.platform, 'openharmony');
assert.strictEqual(process.arch, 'arm64');
assert.strictEqual(process.cwd(), process.env.TMPDIR);
assert.strictEqual(statSync('.').mode & 0o777, 0o700);
const { v8, openssl, sqlite, zstd, undici } = process.versions;
console.log(process.execPath, process.version, process.platform, process.arch, { v8, openssl, sqlite, zstd, undici });

function runNode(flags, program) {
  return execFileSync(process.execPath, [...flags, '-e', program], { encoding: 'utf8', timeout: 10000 }).trim();
}

await test('Inspector accepts combined destinations and rejects empty fields', () => {
  assert.strictEqual(runNode(['--inspect-publish-uid=http,stderr'], 'console.log(42)'), '42');
  for (const value of [',http', 'stderr,', 'http,,stderr', ',', 'invalid']) {
    const result = spawnSync(process.execPath, [`--inspect-publish-uid=${value}`, '-p', '42'],
                             { encoding: 'utf8', timeout: 10000 });
    assert.strictEqual(result.status, 9, value);
    assert.strictEqual(result.stdout, '');
    assert.match(result.stderr, /--inspect-publish-uid destination can be stderr or http/);
  }
});

await test('V8 executes optimized machine code', () => {
  // kOptimized is bit 4 in this release's deps/v8/src/runtime/runtime.h.
  const result = runNode(['--allow-natives-syntax'], `
    function sum(n) { let r = 0; for (let i = 0; i < n; i++) r += i; return r; }
    %PrepareFunctionForOptimization(sum);
    sum(10); sum(20);
    %OptimizeFunctionOnNextCall(sum);
    console.log(sum(200), %GetOptimizationStatus(sum) & 16);
  `);
  assert.strictEqual(result, '19900 16');
});

await test('WASM add module compiled in main and executed in a worker', async () => {
  const bytes = Buffer.from(
    '0061736d0100000001070160027f7f017f030201000707010361646400000a09010700200020016a0b', 'hex');
  const worker = new Worker(`
    const { parentPort, workerData, isMainThread } = require('node:worker_threads');
    const { add } = new WebAssembly.Instance(workerData).exports;
    parentPort.postMessage([isMainThread, add(20, 22)]);
  `, { eval: true, workerData: await WebAssembly.compile(bytes) });
  const [[reply], [status]] = await Promise.all([once(worker, 'message'), once(worker, 'exit')]);
  assert.deepStrictEqual(reply, [false, 42]);
  assert.strictEqual(status, 0);
});

await test('ESM, typed source, file modes, child permissions and SIGUSR2', async () => {
  const file = '模块 check.mts';
  writeFileSync(file, 'export const text: string = "成功";', { mode: 0o600, flag: 'wx' });
  assert.strictEqual(statSync(file).mode & 0o777, 0o600);
  chmodSync(file, 0o400);
  assert.strictEqual(statSync(file).mode & 0o777, 0o400);
  assert.strictEqual((await import(pathToFileURL(file))).text, '成功');
  const ack = runNode(['--permission', `--allow-fs-read=${process.cwd()}`], `
    const fs = require('node:fs');
    const assert = require('node:assert/strict');
    assert.match(fs.readFileSync('${file}', 'utf8'), /成功/);
    assert.throws(() => fs.writeFileSync('blocked', ''), { code: 'ERR_ACCESS_DENIED' });
    const timer = setTimeout(() => process.exit(1), 5000);
    process.once('SIGUSR2', () => { clearTimeout(timer); console.log('收到'); });
    process.kill(process.pid, 'SIGUSR2');
  `);
  assert.strictEqual(ack, '收到');
});

await test('Ed25519 sign/verify and WebCrypto SHA-256', async () => {
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const bytes = Buffer.from('abc');
  const signature = sign(null, bytes, privateKey);
  assert.ok(verify(null, bytes, publicKey, signature));
  assert.ok(!verify(null, Buffer.from('xyz'), publicKey, signature));
  const digest = await webcrypto.subtle.digest('SHA-256', bytes);
  assert.strictEqual(Buffer.from(digest).toString('hex'),
                     'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
});

await test('SQLite persists compressed Zstandard bytes across reopen', () => {
  const file = '会话 test.db';
  const content = Buffer.from('鸿蒙 Node\n'.repeat(16000));
  const db = new DatabaseSync(file);
  try {
    db.exec('CREATE TABLE logs (data BLOB NOT NULL)');
    db.prepare('INSERT INTO logs VALUES (?)').run(zstdCompressSync(content));
  } finally {
    db.close();
  }
  const reopened = new DatabaseSync(file, { readOnly: true });
  try {
    const { data } = reopened.prepare('SELECT data FROM logs').get();
    assert.ok(zstdDecompressSync(data).equals(content));
  } finally {
    reopened.close();
  }
});

// SOCKS5 with domain addressing: only the proxy resolves the registry name.
async function take(socket, count) {
  let data;
  while ((data = socket.read(count)) === null) {
    assert.ok(!socket.destroyed && !socket.readableEnded, 'unexpected EOF');
    await once(socket, 'readable');
  }
  return data;
}

async function registry(options) {
  const host = 'registry.npmjs.org';
  const proxy = net.connect(10808, '127.0.0.1');
  proxy.setTimeout(15000, () => proxy.destroy(new Error('SOCKS5 timeout')));
  let secure;
  try {
    await once(proxy, 'connect');
    proxy.write(Buffer.from([5, 1, 0]));
    assert.deepStrictEqual([...await take(proxy, 2)], [5, 0]);
    proxy.write(Buffer.from([5, 1, 0, 3, host.length, ...Buffer.from(host), 1, 187]));
    assert.deepStrictEqual([...await take(proxy, 3)], [5, 0, 0]);
    const [type] = await take(proxy, 1);
    const size = type === 3 ? (await take(proxy, 1))[0] : { 1: 4, 4: 16 }[type];
    assert.ok(size, 'unknown SOCKS5 address');
    await take(proxy, size + 2);
    secure = tls.connect({ socket: proxy, servername: host, rejectUnauthorized: true, ...options });
    await once(secure, 'secureConnect');
    assert.strictEqual(secure.authorized, true);
    secure.write(`GET /-/ping HTTP/1.1\r\nHost: ${host}\r\nConnection: close\r\n\r\n`);
    assert.match((await take(secure, 13)).toString(), /^HTTP\/1\.[01] 200 /);
  } finally {
    secure?.destroy();
    proxy.destroy();
  }
}

await test('registry.npmjs.org via SOCKS5h, verified TLS and HTTP 200', () => registry());

if (target === 'v24.24.0') {
  await test('Socket-backed stdio supports fstat, WASI and data transfer', () => {
    const child = spawnSync(process.execPath, ['-e', `
      const fs = require('node:fs');
      const assert = require('node:assert/strict');
      const fstat = require('node:util').promisify(fs.fstat);
      (async () => {
        for (const fd of [0, 1, 2]) {
          assert(fs.fstatSync(fd).isSocket());
          assert((await fstat(fd)).isSocket());
        }
        const closed = fs.openSync('/dev/null', 'r');
        fs.closeSync(closed);
        assert.throws(() => fs.fstatSync(closed), { code: 'EBADF' });
        await assert.rejects(fstat(closed), { code: 'EBADF' });
        const { WASI } = require('node:wasi');
        new WASI({ version: 'preview1' });
        process.stdin.pipe(process.stdout);
      })();
    `], { encoding: 'utf8', input: 'stdio round trip', timeout: 10000 });
    assert.strictEqual(child.status, 0, child.stderr);
    assert.strictEqual(child.stdout, 'stdio round trip');
  });

  await test('IDNA joiners require a valid preceding character', () => {
    assert.ok(!URL.canParse('https://\u0bb9\u200d/'));
    assert.ok(!URL.canParse('https://\u0bb9\u200c/'));
    assert.ok(URL.canParse('https://\u0bb9\u0bcd\u200d/'));
  });

  await test('24.24 bundled libraries and recent Buffer/HTTP APIs', () => {
    assert.strictEqual(process.versions.undici, '7.30.4');
    assert.strictEqual(process.versions.zstd, '1.6.0');
    assert.strictEqual(Buffer.stringLength(Buffer.from('鸿蒙')), 2);
    assert.ok(http.isValidHeaderName('X-Request-Id'));
    assert.ok(!http.isValidHeaderValue('a\r\nb'));
  });
  await test('24.24 TLS identity accepts a matching bracketed IPv6 address only', () => {
    const cert = { subjectaltname: 'IP Address:::1' };
    assert.strictEqual(tls.checkServerIdentity('[::1]', cert), undefined);
    assert.strictEqual(tls.checkServerIdentity('[::2]', cert).code, 'ERR_TLS_CERT_ALTNAME_INVALID');
  });
  await test('24.24 TLS rejects the real registry with an explicitly empty CA list', async () => {
    await assert.rejects(registry({ ca: [] }), {
      code: /^(UNABLE_TO_GET_ISSUER_CERT_LOCALLY|UNABLE_TO_VERIFY_LEAF_SIGNATURE|SELF_SIGNED_CERT_IN_CHAIN)$/,
    });
  });
}
