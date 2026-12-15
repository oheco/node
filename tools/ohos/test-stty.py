#!/usr/bin/env python3
"""Read the terminal flags inspected by the upstream pseudo-tty suite."""

import sys
import termios

if sys.argv[1:] not in ([], ['-a']):
    sys.exit('Only stty and stty -a are supported by this test helper')

attrs = termios.tcgetattr(0)
print('echo' if attrs[3] & termios.ECHO else '-echo',
      'onlcr' if attrs[1] & termios.ONLCR else '-onlcr')
