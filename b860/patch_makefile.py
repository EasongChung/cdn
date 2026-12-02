#!/usr/bin/env python3
"""在 U-Boot arch/arm/dts/Makefile 的 GXL dtb 列表中加入 B860 板级 dtb。"""
from pathlib import Path
import sys

p = Path('arch/arm/dts/Makefile')
t = p.read_text()
needle = '\tmeson-gxl-s905x-libretech-cc.dtb \\\n'
if needle not in t:
    print('ERROR: Makefile anchor not found', file=sys.stderr)
    sys.exit(1)
if 'meson-gxl-s905l3b-b860.dtb' not in t:
    t = t.replace(needle, needle + '\tmeson-gxl-s905l3b-b860.dtb \\\n', 1)
    p.write_text(t)
    print('Makefile patched')
else:
    print('Makefile already patched')
