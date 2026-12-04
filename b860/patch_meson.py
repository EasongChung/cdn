#!/usr/bin/env python3
"""B860 (GXLX3 / S905L3B) mach-meson board patches.

1) board-gx.c   : clamp get_effective_memsize() to the usable DRAM window
2) board-info.c : teach show_board_info() about GXLX3 / S905L3B

Why the memsize clamp is required
---------------------------------
The stock firmware on this part reports the DRAM size as 2049 MiB (0x801 in
AO_SEC_GP_CFG0) on a 2 GiB device, while the top 128 MiB of real DRAM is
carved out by the secure world (BL30 / BL31).  Advertising the full range to
the OS makes Linux place its early page tables past the physically backed
memory and abort with "Asynchronous SError Interrupt" inside
__memset()/early_pgtable_alloc() the moment the MMU is enabled -- the kernel
produces zero console output until earlycon is added.  The inflated size also
pushes U-Boot's own relocation and the FDT/ramdisk copies above the carve-out.

Clamping to 0x78000000 (1920 MiB) is applied on GXLX3 only, so every other
Meson board keeps its fully usable DRAM.
"""
from pathlib import Path
import re
import sys

BOARD_GX = Path('arch/arm/mach-meson/board-gx.c')
BOARD_INFO = Path('arch/arm/mach-meson/board-info.c')

TAB = '\t'
USABLE_DRAM = '0x78000000UL'

HELPER = (
    '/*\n'
    ' * B860 (GXLX3 / S905L3B) board specifics.\n'
    ' *\n'
    ' * AO_SEC_SOCINFO carries the SoC major id in bits 31:24 (0x3f == GXLX3).\n'
    ' * The firmware on this part reports 2049 MiB of DRAM on a 2 GiB device while\n'
    ' * the top 128 MiB is reserved by the secure world, so only 0x78000000 is\n'
    ' * usable by the normal world.\n'
    ' */\n'
    '#define B860_AO_SEC_SOCINFO\t0xc8100220\n'
    '#define B860_GXLX3_SOC_ID\t0x3f\n'
    '#define B860_GXLX_USABLE_DRAM\t' + USABLE_DRAM + '\n'
    '\n'
    'static inline int b860_is_gxlx3(void)\n'
    '{\n'
    '\treturn (readl(B860_AO_SEC_SOCINFO) >> 24) == B860_GXLX3_SOC_ID;\n'
    '}\n'
    '\n'
)

NEW_FUNC = (
    'phys_size_t get_effective_memsize(void)\n'
    '{\n'
    '\tphys_size_t size;\n'
    '\n'
    '\t/* Size is reported in MiB, convert it in bytes */\n'
    '\tsize = ((readl(GX_AO_SEC_GP_CFG0) & GX_AO_MEM_SIZE_MASK) >>\n'
    '\t\tGX_AO_MEM_SIZE_SHIFT) * SZ_1M;\n'
    '\n'
    '\t/*\n'
    '\t * Handing the full firmware-reported range to the OS makes Linux place\n'
    '\t * early page tables beyond the physically backed memory and abort with\n'
    '\t * an Asynchronous SError in __memset()/early_pgtable_alloc() right\n'
    '\t * after the MMU is enabled.  It also pushes U-Boot\'s own relocation\n'
    '\t * and the FDT/ramdisk copies above the secure carve-out.  Clamp on\n'
    '\t * GXLX3 only, other Meson boards keep their fully usable DRAM.\n'
    '\t */\n'
    '\tif (size > B860_GXLX_USABLE_DRAM && b860_is_gxlx3())\n'
    '\t\tsize = B860_GXLX_USABLE_DRAM;\n'
    '\n'
    '\treturn size;\n'
    '}'
)

FUNC_RE = re.compile(
    r'phys_size_t\s+get_effective_memsize\s*\(\s*void\s*\)\s*\{.*?\n\}',
    re.S)


def patch_board_gx():
    text = BOARD_GX.read_text()
    if 'B860_GXLX_USABLE_DRAM' in text:
        print('board-gx.c: already patched')
        return
    m = FUNC_RE.search(text)
    if not m:
        sys.exit('ERROR: get_effective_memsize() not found in board-gx.c')
    text = text[:m.start()] + HELPER + NEW_FUNC + text[m.end():]
    BOARD_GX.write_text(text)
    print('board-gx.c: patched (mem clamp @ %s)' % USABLE_DRAM)


def patch_board_info():
    text = BOARD_INFO.read_text()
    if '"GXLX3"' in text:
        print('board-info.c: already patched')
        return

    soc_re = re.compile(r'([ \t]*\{[ \t]*"GXLX",[ \t]*0x26[ \t]*\},[^\n]*\n)')
    m = soc_re.search(text)
    if not m:
        sys.exit('ERROR: GXLX soc_id entry not found in board-info.c')
    ins = TAB + '{ "GXLX3", 0x3f },\t/* ZTE B860AV3.2-T / S905L3B */\n'
    text = text[:m.end()] + ins + text[m.end():]

    pkg_re = re.compile(
        r'([ \t]*\{[ \t]*"S905L",[ \t]*0x21,[ \t]*0xc0,[ \t]*0xf0[ \t]*\},[^\n]*\n)')
    m = pkg_re.search(text)
    if not m:
        sys.exit('ERROR: S905L package entry not found in board-info.c')
    ins = TAB + '{ "S905L3B", 0x3f, 0xc0, 0xf0 },\n'
    text = text[:m.end()] + ins + text[m.end():]

    BOARD_INFO.write_text(text)
    print('board-info.c: patched (GXLX3 / S905L3B)')


if __name__ == '__main__':
    patch_board_gx()
    patch_board_info()
