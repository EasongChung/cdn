#!/usr/bin/env python3
"""Inject a one-shot xHCI register dump ahead of the fatal BUG() in
drivers/usb/host/xhci-ring.c.

Why: the first HC command after 'Starting the controller' (Enable Slot) never
completes, so xhci_wait_for_event() times out and calls BUG(), which resets the
SoC.  By the time the console comes back every register that would explain the
failure is gone.  Printing the state from inside the failure path is the only
way to see it.

The dump is diagnostic only and must be removed once USB works.
"""

import sys

PATH = "drivers/usb/host/xhci-ring.c"

MARK_BEGIN = "/* B860 DIAG DUMP BEGIN */"
MARK_END = "/* B860 DIAG DUMP END */"

DUMP_FN = r"""/* B860 DIAG DUMP BEGIN */
/*
 * Diagnostic: snapshot the xHCI/DWC3/meson-PHY state at the moment a command
 * completion event fails to arrive.  Offsets follow the xHCI 1.0 register map
 * (operational 0x00.., runtime 0x1000..) for a controller mapped at
 * 0xc9000000, and the meson USB glue/PHY blocks at 0xd0078080/0xd0078000.
 */
static void b860_xhci_dump(void)
{
	volatile u32 *h = (volatile u32 *)0xc9000000UL;
	volatile u32 *d = (volatile u32 *)0xc900c100UL;
	volatile u32 *g = (volatile u32 *)0xd0078080UL;
	volatile u32 *p0 = (volatile u32 *)0xd0078000UL;
	volatile u32 *p1 = (volatile u32 *)0xd0078020UL;

	printf("B860-XHCI USBCMD=%08x USBSTS=%08x PAGESZ=%08x DNCTRL=%08x\n",
	       h[0x00 / 4], h[0x04 / 4], h[0x08 / 4], h[0x14 / 4]);
	printf("B860-XHCI CRCR=%08x%08x DCBAAP=%08x%08x CONFIG=%08x\n",
	       h[0x1c / 4], h[0x18 / 4], h[0x34 / 4], h[0x30 / 4],
	       h[0x38 / 4]);
	printf("B860-XHCI ERSTSZ=%08x ERSTBA=%08x%08x ERDP=%08x%08x\n",
	       h[0x1020 / 4], h[0x102c / 4], h[0x1028 / 4],
	       h[0x1034 / 4], h[0x1030 / 4]);
	printf("B860-XHCI PORTSC1=%08x PORTSC2=%08x\n",
	       h[0x400 / 4], h[0x410 / 4]);
	printf("B860-DWC3 GCTL=%08x GHWPARAMS0=%08x GHWPARAMS1=%08x GHWPARAMS3=%08x\n",
	       d[0x10 / 4], d[0x40 / 4], d[0x44 / 4], d[0x4c / 4]);
	printf("B860-DWC3 GUSB2PHYCFG0=%08x GUSB2PHYCFG1=%08x GUSB3PIPECTL0=%08x\n",
	       d[0x100 / 4], d[0x104 / 4], d[0x1c0 / 4]);
	printf("B860-GLUE R0=%08x R1=%08x R2=%08x R4=%08x R5=%08x\n",
	       g[0], g[1], g[2], g[4], g[5]);
	printf("B860-PHY0 R0=%08x R1=%08x PHY1 R0=%08x R1=%08x\n",
	       p0[0], p0[1], p1[0], p1[1]);
}
/* B860 DIAG DUMP END */

"""

CALL = """\tprintf("XHCI timeout on event type %d... cannot recover.\\n", expected);
\tb860_xhci_dump();
\tBUG();"""

ORIG = """\tprintf("XHCI timeout on event type %d... cannot recover.\\n", expected);
\tBUG();"""


def main():
    src = open(PATH).read()

    if MARK_BEGIN in src:
        print("already patched, nothing to do")
        return 0

    if ORIG not in src:
        print("FATAL: timeout/BUG block not found", file=sys.stderr)
        return 1

    anchor = "union xhci_trb *xhci_wait_for_event(struct xhci_ctrl *ctrl, trb_type expected)"
    if anchor not in src:
        print("FATAL: xhci_wait_for_event definition not found", file=sys.stderr)
        return 1

    src = src.replace(anchor, DUMP_FN + anchor, 1)
    src = src.replace(ORIG, CALL, 1)

    open(PATH, "w").write(src)
    print("patched", PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
