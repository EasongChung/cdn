#!/usr/bin/env python3
"""Inject a one-shot xHCI register dump ahead of the fatal BUG() in
drivers/usb/host/xhci-ring.c.

Why: the first HC command after 'Starting the controller' (Enable Slot) never
completes, so xhci_wait_for_event() times out and calls BUG(), which resets the
SoC.  Every register that would explain the failure is gone by the time the
console comes back.

First revision of this script hardcoded hcor = 0xc9000000 + 0x40 and therefore
read capability registers by mistake: on this controller CAPLENGTH is 0x20, so
the whole dump was shifted by 0x20 and told us nothing.  This revision derives
hcor and the runtime block from the controller itself (cr_capbase CAPLENGTH,
cr_rtsoff) and also dumps the command ring / event ring contents so a fetch
problem is visible from the CPU side.

Diagnostic only; remove once USB works.
"""

import sys

PATH = "drivers/usb/host/xhci-ring.c"

MARK_BEGIN = "/* B860 DIAG DUMP BEGIN */"

DUMP_FN = r"""/* B860 DIAG DUMP BEGIN */
#define B860_HCCR	0xc9000000UL

static void b860_xhci_dump(void)
{
	volatile u32 *cc = (volatile u32 *)B860_HCCR;
	volatile u32 *op;
	volatile u32 *rt;
	volatile u32 *g = (volatile u32 *)0xd0078080UL;
	volatile u32 *p0 = (volatile u32 *)0xd0078000UL;
	volatile u32 *p1 = (volatile u32 *)0xd0078020UL;
	u32 caplen, dboff, rtsoff;
	u32 crcr_lo, erdp_lo, erdp_hi;
	volatile u32 *cmd;
	volatile u32 *evt;

	caplen = cc[0] & 0xff;
	dboff = cc[0x14 / 4];
	rtsoff = cc[0x18 / 4] & ~0x1fUL;
	op = (volatile u32 *)(B860_HCCR + caplen);
	rt = (volatile u32 *)(B860_HCCR + rtsoff);

	printf("B860-XHCI CAPLEN=%02x DBOFF=%04x RTSOFF=%04x\n",
	       caplen, dboff, rtsoff);
	printf("B860-XHCI USBCMD=%08x USBSTS=%08x CONFIG=%08x\n",
	       op[0x00 / 4], op[0x04 / 4], op[0x38 / 4]);

	crcr_lo = op[0x18 / 4];
	printf("B860-XHCI CRCR=%08x%08x DCBAAP=%08x%08x\n",
	       op[0x1c / 4], crcr_lo, op[0x34 / 4], op[0x30 / 4]);
	printf("B860-XHCI ERSTSZ=%08x ERSTBA=%08x%08x\n",
	       rt[0x20 / 4], rt[0x2c / 4], rt[0x28 / 4]);
	erdp_lo = rt[0x30 / 4];
	erdp_hi = rt[0x34 / 4];
	printf("B860-XHCI ERDP=%08x%08x PORTSC1=%08x PORTSC2=%08x\n",
	       erdp_hi, erdp_lo, op[0x400 / 4], op[0x410 / 4]);

	/* command ring: what the controller is supposed to fetch */
	if ((crcr_lo & ~0x3fUL) != 0) {
		cmd = (volatile u32 *)(uintptr_t)(crcr_lo & ~0x3fUL);
		printf("B860-CMDTRB %08x %08x %08x %08x\n",
		       cmd[0], cmd[1], cmd[2], cmd[3]);
	}
	/* event ring: what the controller was supposed to write */
	if ((erdp_lo & ~0x3fUL) != 0) {
		evt = (volatile u32 *)(uintptr_t)(erdp_lo & ~0x3fUL);
		printf("B860-EVTTRB %08x %08x %08x %08x\n",
		       evt[0], evt[1], evt[2], evt[3]);
	}

	printf("B860-DWC3 GCTL=%08x GHWPARAMS3=%08x GUSB2PHYCFG0=%08x GUSB2PHYCFG1=%08x\n",
	       *(volatile u32 *)0xc900c110UL, *(volatile u32 *)0xc900c14cUL,
	       *(volatile u32 *)0xc900c200UL, *(volatile u32 *)0xc900c204UL);
	printf("B860-GLUE R0=%08x R1=%08x R2=%08x R4=%08x R5=%08x\n",
	       g[0], g[1], g[2], g[4], g[5]);
	printf("B860-PHY0 R0=%08x PHY1 R0=%08x\n", p0[0], p1[0]);
}
/* B860 DIAG DUMP END */

"""

CALL = """\tprintf("XHCI timeout on event type %d... cannot recover.\\n", expected);
\tb860_xhci_dump();
\tBUG();"""

ORIG = """\tprintf("XHCI timeout on event type %d... cannot recover.\\n", expected);
\tBUG();"""

ANCHOR = "union xhci_trb *xhci_wait_for_event(struct xhci_ctrl *ctrl, trb_type expected)"


def main():
    src = open(PATH).read()

    if MARK_BEGIN in src:
        print("already patched, nothing to do")
        return 0

    if ORIG not in src:
        print("FATAL: timeout/BUG block not found", file=sys.stderr)
        return 1

    if ANCHOR not in src:
        print("FATAL: xhci_wait_for_event definition not found", file=sys.stderr)
        return 1

    src = src.replace(ANCHOR, DUMP_FN + ANCHOR, 1)
    src = src.replace(ORIG, CALL, 1)

    open(PATH, "w").write(src)
    print("patched", PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
