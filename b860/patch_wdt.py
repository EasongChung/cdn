#!/usr/bin/env python3
"""B860 GXLX3: disable the AO watchdog left armed by BL2.

Amlogic BL2 arms the AO watchdog before handing over to BL33.  Upstream
U-Boot v2020.07 has no Meson WDT driver (meson_gxbb_wdt was added in 2022),
so nothing kicks it: BL33 is reset a few seconds after the banner and ATF
prints "bl31 reboot reason: 0x1".

This script injects a watchdog-disable hook into
arch/arm/mach-meson/board-common.c at two points:
  * board_early_init_f() - runs before console/serial init
  * board_init()         - fallback in case BOARD_EARLY_INIT_F is not enabled

Idempotent: re-running on an already patched tree is a no-op.
"""
from pathlib import Path
import sys

SRC = Path('arch/arm/mach-meson/board-common.c')
MARK = 'B860 GXLX3 watchdog disable BEGIN'

HELPER = '''/* --- B860 GXLX3 watchdog disable BEGIN --- */
/*
 * BL2 jumps to BL33 with the AO watchdog still enabled and a timeout of
 * roughly 10 s.  U-Boot v2020.07 ships no Meson WDT driver, so the timer is
 * never kicked and BL33 gets reset mid-boot.
 *
 * AO WDT @ 0xc11098d0: CTRL = 0x00 (enable = BIT(18)), RSET = 0x0c (write 0).
 * The block is watchdog-only, so clearing the enable bit cannot disturb
 * anything else.  Done via a raw pointer to avoid depending on <asm/io.h>.
 */
static void b860_wdt_disable(void)
{
	volatile u32 *wdt = (volatile u32 *)0xc11098d0UL;

	wdt[3] = 0;			/* RSET: kick once   */
	wdt[0] &= ~(1u << 18);		/* CTRL: clear enable */
	wdt[3] = 0;			/* RSET: kick again   */
}

int board_early_init_f(void)
{
	b860_wdt_disable();
	return 0;
}
/* --- B860 GXLX3 watchdog disable END --- */

'''


def main() -> int:
    if not SRC.exists():
        print('ERROR: %s not found' % SRC, file=sys.stderr)
        return 1

    text = SRC.read_text()

    if MARK in text:
        print('board-common.c: watchdog hook already present')
        return 0

    anchor = '__weak int board_init(void)'
    if anchor not in text:
        print('ERROR: anchor "%s" not found' % anchor, file=sys.stderr)
        return 1

    text = text.replace(anchor, HELPER + anchor, 1)

    body_old = '__weak int board_init(void)\n{\n\treturn 0;\n}'
    body_new = '__weak int board_init(void)\n{\n\tb860_wdt_disable();\n\treturn 0;\n}'
    if body_old not in text:
        print('ERROR: board_init() body not in expected form', file=sys.stderr)
        return 1
    text = text.replace(body_old, body_new, 1)

    SRC.write_text(text)
    print('board-common.c: injected b860_wdt_disable() + board_early_init_f()')
    return 0


if __name__ == '__main__':
    sys.exit(main())
