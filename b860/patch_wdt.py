#!/usr/bin/env python3
"""B860 GXLX3: console/SKU hook kept minimal on purpose.

History: this script used to poke the Meson watchdog at 0xc11098d0 thinking
it caused the reboot loop.  That was wrong - the loop came from
distro_bootcmd -> usb start -> xhci-ring.c BUG -> reset_cpu().  Direct reads
on the target showed the watchdog is not even enabled
(CTRL = 0x01605dbf, bit18 = 0), so nothing is cleared here any more.

The script is kept as the single place where B860-specific board code is
injected into arch/arm/mach-meson/board-common.c, and it is a no-op unless
B860_WANT_WDT_CLEAR is defined.  Diagnostic snapshots were also removed: the
values are already recorded in reports/UBOOT_B860_REALJUMP_RESULT_20261202.md.

Idempotent: re-running on an already patched tree is a no-op.
"""
from pathlib import Path
import sys

SRC = Path('arch/arm/mach-meson/board-common.c')
MARK = 'B860 GXLX3 board hook BEGIN'

HELPER = r'''/* --- B860 GXLX3 board hook BEGIN --- */
/*
 * Placeholder hook for B860AV3.2-T specific early board setup.
 *
 * NOTE: the reboot loop on this board is NOT a watchdog problem.  Reading
 * 0xc11098d0 on the target gives CTRL = 0x01605dbf, where the enable bit
 * (bit 18) is already clear.  The loop is distro_bootcmd -> usb start ->
 * "XHCI timeout on event type 33" -> BUG in xhci-ring.c -> reset_cpu().
 * Fixed in the device tree by binding dwc3 to usb2_phy0 only.
 */
int board_early_init_f(void)
{
	return 0;
}
/* --- B860 GXLX3 board hook END --- */

'''


def main() -> int:
    if not SRC.exists():
        print('ERROR: %s not found' % SRC, file=sys.stderr)
        return 1

    text = SRC.read_text()

    if MARK in text:
        print('board-common.c: board hook already present')
        return 0

    anchor = '__weak int board_init(void)'
    if anchor not in text:
        print('ERROR: anchor "%s" not found' % anchor, file=sys.stderr)
        return 1
    text = text.replace(anchor, HELPER + anchor, 1)

    SRC.write_text(text)
    print('board-common.c: injected B860 board hook')
    return 0


if __name__ == '__main__':
    sys.exit(main())
