#!/usr/bin/env python3
"""静态验收 u-boot.bin：内嵌 DTB 板型 compatible 与文件尺寸。"""
from pathlib import Path
import sys

d = Path('u-boot.bin').read_bytes()
print('size', len(d))
print('first8', d[:8].hex())

i = d.find(b'\xd0\x0d\xfe\xed')
if i < 0:
    print('ERROR: no embedded FDT', file=sys.stderr)
    sys.exit(1)
total = int.from_bytes(d[i+4:i+8], 'big')
off_strings = int.from_bytes(d[i+12:i+16], 'big')
ss = d[i+off_strings:i+total]
for k in [b's905l3b', b'meson-gxlx', b'meson-gxl', b'amlogic,s905l']:
    print(k.decode(), '->', k in ss)
if b's905l3b' not in ss and b'meson-gxlx' not in ss:
    print('ERROR: board compatible missing', file=sys.stderr)
    sys.exit(1)
secs = (len(d) + 511) // 512
print('sectors', secs)
if secs > 1270:
    print('WARNING: payload exceeds 1270 sectors', file=sys.stderr)
