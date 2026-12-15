"""Run native checks and an interactive REPL against an absolute Node binary."""

import argparse
import ctypes
import os
from pathlib import Path
import pty
import select
import subprocess
import tempfile
import termios
import time


def expect(fd, text):
    deadline = time.monotonic() + 10
    output = bytearray()
    while text.encode() not in output:
        wait = deadline - time.monotonic()
        if wait <= 0 or not select.select([fd], [], [], wait)[0]:
            raise TimeoutError(f'REPL did not print {text!r}: {output[-512:]!r}')
        chunk = os.read(fd, 4096)
        if not chunk:
            raise EOFError(f'REPL exited before {text!r}')
        output.extend(chunk)


def check_repl(node, env):
    master, slave = pty.openpty()
    try:
        termios.tcsetwinsize(slave, (24, 100))
        repl = subprocess.Popen([node, '-i'], env=env, cwd=env['HOME'], start_new_session=True,
                                stdin=slave, stdout=slave, stderr=slave)
        try:
            expect(master, '> ')
            os.write(master, b'(\r')
            expect(master, '| ')
            os.write(master, b'\x03')
            expect(master, '> ')
            # The expected string cannot be matched by an echo of the input.
            os.write(master, "console.log(process.stdin.isTTY && process.stdout.isTTY, '鸿蒙' + '终端')\r".encode())
            expect(master, 'true 鸿蒙终端')
            os.write(master, b'.exit\r')
            if repl.wait(timeout=10) != 0:
                raise RuntimeError(f'REPL exited with {repl.returncode}')
        finally:
            if repl.poll() is None:
                repl.kill()
                repl.wait()
    finally:
        os.close(slave)
        os.close(master)


def check_time_zone(node, env):
    service = ctypes.CDLL('libtime_service_ndk.so')
    get_zone = service.OH_TimeService_GetTimeZone
    get_zone.argtypes = [ctypes.c_char_p, ctypes.c_uint32]
    get_zone.restype = ctypes.c_int
    buf = ctypes.create_string_buffer(128)
    if get_zone(buf, len(buf)) != 0 or not buf.value:
        raise RuntimeError('unable to read the system time zone')
    system = buf.value.decode('ascii')
    check = '''
      const { strictEqual } = require('node:assert');
      const actual = Intl.DateTimeFormat().resolvedOptions().timeZone;
      const expected = Intl.DateTimeFormat('en', { timeZone: process.argv[1] });
      strictEqual(actual, expected.resolvedOptions().timeZone);
      console.log('Time zone', actual, process.env.TZ ? 'override' : 'system');
    '''
    for zone in (None, 'UTC', 'America/New_York'):
        subprocess.run([node, '-e', check, zone or system], check=True, timeout=10,
                       env=dict(env, TZ=zone) if zone else env, cwd=env['HOME'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('node', type=Path, help='absolute path to the signed Node executable')
    parser.add_argument('--baseline-24-21', action='store_true',
                        help='only exercise shared checks on v24.21.0; not release acceptance')
    args = parser.parse_args()
    if not args.node.is_absolute() or not args.node.is_file() or not os.access(args.node, os.X_OK):
        parser.error('expected an absolute path to an executable file')
    root = os.environ.get('TMPDIR', '')
    if not os.path.isabs(root):
        parser.error('set TMPDIR to private temporary storage')
    version = 'v24.21.0' if args.baseline_24_21 else 'v24.24.0'
    label = 'baseline only' if args.baseline_24_21 else 'native acceptance'
    with tempfile.TemporaryDirectory(prefix='node runtime ', dir=root) as work:
        env = dict(HOME=work, TMPDIR=work, XDG_CONFIG_HOME=work, XDG_CACHE_HOME=work,
                   LANG='C.UTF-8', TERM='xterm', NODE_REPL_HISTORY='', NODE_DISABLE_COLORS='1')
        script = Path(__file__).resolve().with_suffix('.mjs')
        subprocess.run([args.node, script, version], check=True, env=env, cwd=work, timeout=90)
        check_repl(args.node, env)
        if not args.baseline_24_21:
            check_time_zone(args.node, env)
    print(f'PASS {label}: {version}, including PTY REPL, Ctrl-C and Chinese output')


if __name__ == '__main__':
    main()
