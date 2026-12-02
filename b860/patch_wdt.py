#!/usr/bin/env python3
"""B860 GXLX3: disable the watchdog left armed by BL2, with diagnostics.

Amlogic BL2 arms a watchdog before handing over to BL33.  Upstream U-Boot
v2020.07 has no Meson WDT driver (meson_gxbb_wdt was added in 2022), so
nothing kicks it: BL33 is reset a few seconds after the banner and ATF
prints "bl31 reboot reason: 0x1".

Round 1 (blind clear at 0xc11098d0) did NOT stop the reset, so this version
adds before/after/later register snapshots printed from board_late_init(),
which runs with a working console and before autoboot.

Injected into arch/arm/mach-meson/board-common.c:
  * board_early_init_f() - snapshot + clear, before console init
  * board_late_init()    - print the snapshots (serial is up by then)

Read-only apart from clearing the enable bit, so a wrong address cannot
disturb anything beyond the WDT block itself.
"""
from pathlib import Path
import sys

SRC = Path('arch/arm/mach-meson/board-common.c')
MARK = 'B860 GXLX3 watchdog disable BEGIN'

HELPER = r'''/* --- B860 GXLX3 watchdog disable BEGIN --- */
/*
 * BL2 jumps to BL33 with a watchdog still armed and a timeout of roughly
 * 10 s.  U-Boot v2020.07 ships no Meson WDT driver, so the timer is never
 * kicked and BL33 gets reset mid-boot ("bl31 reboot reason: 0x1").
 *
 * WDT @ 0xc11098d0: CTRL = 0x00 (enable = BIT(18)), TCNT = 0x08,
 * RSET = 0x0c (write 0 to kick).  Raw pointer access avoids depending on
 * <asm/io.h> being included here.
 */
#define B860_WDT_BASE		0xc11098d0UL

static u32 b860_wdt_dbg[6];	/* [0..3] regs before, [4] CTRL after clear,
				 * [5] CTRL seen from board_late_init() */

static inline u32 b860_rd(u32 off)
{
	return *(volatile u32 *)(B860_WDT_BASE + off);
}

static inline void b860_wr(u32 off, u32 val)
{
	*(volatile u32 *)(B860_WDT_BASE + off) = val;
}

static void b860_wdt_disable(void)
{
	b860_wr(0x0c, 0);				/* RSET: kick once   */
	b860_wr(0x00, b860_rd(0x00) & ~(1u << 18));	/* CTRL: clear enable */
	b860_wr(0x0c, 0);				/* RSET: kick again  */
}

int board_early_init_f(void)
{
	b860_wdt_dbg[0] = b860_rd(0x00);
	b860_wdt_dbg[1] = b860_rd(0x04);
	b860_wdt_dbg[2] = b860_rd(0x08);
	b860_wdt_dbg[3] = b860_rd(0x0c);

	b860_wdt_disable();

	b860_wdt_dbg[4] = b860_rd(0x00);
	return 0;
}

void b860_wdt_report(void)
{
	b860_wdt_dbg[5] = b860_rd(0x00);
	printf("B860-WDT pre=%08x %08x %08x %08x post=%08x later=%08x\n",
	       b860_wdt_dbg[0], b860_wdt_dbg[1], b860_wdt_dbg[2],
	       b860_wdt_dbg[3], b860_wdt_dbg[4], b860_wdt_dbg[5]);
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

    # board_late_init() is where the console is definitely alive.
    late_old = ('int board_late_init(void)\n'
                '{\n'
                '\tmeson_set_boot_source();\n')
    late_new = ('int board_late_init(void)\n'
                '{\n'
                '\tb860_wdt_report();\n'
                '\tmeson_set_boot_source();\n')
    if late_old not in text:
        print('ERROR: board_late_init() not in expected form', file=sys.stderr)
        return 1
    text = text.replace(late_old, late_new, 1)

    SRC.write_text(text)
    print('board-common.c: injected watchdog clear + diagnostics')
    return 0


if __name__ == '__main__':
    sys.exit(main())
