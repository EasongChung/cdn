#!/usr/bin/env python3
"""静态验收 u-boot.bin：定位内嵌 DTB，检查板型 compatible 与文件尺寸。"""
from pathlib import Path
import sys

d = Path('u-boot.bin').read_bytes()
print('size', len(d))
print('first8', d[:8].hex())

# 搜索所有 FDT magic 候选，选 totalsize 合法的
magic = b'\xd0\x0d\xfe\xed'
pos = 0
found = []
while True:
    i = d.find(magic, pos)
    if i < 0:
        break
    total = int.from_bytes(d[i+4:i+8], 'big')
    if 1024 <= total <= len(d) - i:
        found.append((i, total))
    pos = i + 4
print('FDT candidates:', found)

# 兼容字符串检查：在整个 bin 中找（U-Boot 的 DTB section 可能不按标准 header 布局）
for k in [b's905l3b', b'meson-gxlx', b'amlogic,s905l', b'meson-gxl', b'libretech']:
    locs = []
    p = 0
    while len(locs) < 3:
        j = d.find(k, p)
        if j < 0:
            break
        locs.append(j)
        p = j + 1
    print(k.decode(), '->', locs)

# 判定：板型字符串 anywhere in image
ok = (b's905l3b' in d or b'meson-gxlx' in d)
print('board-compatible-present:', ok)
if not ok:
    print('ERROR: board compatible missing', file=sys.stderr)
    sys.exit(1)

secs = (len(d) + 511) // 512
print('sectors', secs)
if secs > 1270:
    print('WARNING: payload exceeds 1270 sectors', file=sys.stderr)
