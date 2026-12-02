#!/usr/bin/env python3
"""B860 USB bring-up instrumentation for U-Boot v2020.07.

Patches three files:

  drivers/usb/host/xhci-mem.c   - route the Command Ring Control write through a
                                  helper that reports the value the driver
                                  computed, the read-back, and can be switched
                                  to alternative write orders at runtime.
  drivers/usb/host/xhci.c       - optionally re-program CRCR after the
                                  controller is running.
  drivers/usb/host/xhci-ring.c  - dump xHCI/DWC3/glue/PHY state from inside the
                                  command-timeout path.

Runtime switch: the u32 at 0x2ff00000 (set from the console with
`mw.l 0x2ff00000 <bits>`), because that avoids depending on the env API and
survives across a `usb start`.

  bit0 = use two explicit 32-bit writes, high half first
  bit1 = ... then low-half-first as well, and report
  bit2 = re-program CRCR after xhci_start() and report

Measured facts this exists to explain: on this GXLX3 box DCBAAP and CONFIG take
their values while CRCR reads back 0 (halted) / 0x8 (running), and the first
command after 'Starting the controller' never completes.
"""

import sys

MEM = "drivers/usb/host/xhci-mem.c"
MAIN = "drivers/usb/host/xhci.c"
RING = "drivers/usb/host/xhci-ring.c"

MEM_MARK = "/* B860 DIAG MEM BEGIN */"
MAIN_MARK = "/* B860 DIAG MAIN BEGIN */"
RING_MARK = "/* B860 DIAG DUMP BEGIN */"

MEM_HELPERS = r"""/* B860 DIAG MEM BEGIN */
#define B860_MODE_ADDR	0x2ff00000UL

static u32 b860_usbmode(void)
{
	return *(volatile u32 *)B860_MODE_ADDR;
}

static void b860_crcr_program(struct xhci_hcor *hcor, u64 val, u64 trb)
{
	u32 mode = b860_usbmode();
	u32 lo = (u32)val;
	u32 hi = (u32)(val >> 32);
	u8 *reg = (u8 *)&hcor->or_crcr;
	u64 rb;

	printf("B860-CRCR pre trb=%llx val=%llx mode=%x\n",
	       (unsigned long long)trb, (unsigned long long)val, mode);

	if (mode & 1) {
		writel(hi, (void *)(reg + 4));
		writel(lo, (void *)reg);
	} else {
		xhci_writeq(&hcor->or_crcr, val);
	}

	rb = xhci_readq(&hcor->or_crcr);
	printf("B860-CRCR post read=%llx\n", (unsigned long long)rb);

	if (mode & 2) {
		writel(lo, (void *)reg);
		writel(hi, (void *)(reg + 4));
		rb = xhci_readq(&hcor->or_crcr);
		printf("B860-CRCR lo-hi read=%llx\n", (unsigned long long)rb);
	}
}
/* B860 DIAG MEM END */

"""

MEM_ORIG = """\tval_64 = xhci_readq(&hcor->or_crcr);
\tval_64 = (val_64 & (u64) CMD_RING_RSVD_BITS) |
\t\t(trb_64 & (u64) ~CMD_RING_RSVD_BITS) |
\t\tctrl->cmd_ring->cycle_state;
\txhci_writeq(&hcor->or_crcr, val_64);"""

MEM_NEW = """\tval_64 = xhci_readq(&hcor->or_crcr);
\tval_64 = (val_64 & (u64) CMD_RING_RSVD_BITS) |
\t\t(trb_64 & (u64) ~CMD_RING_RSVD_BITS) |
\t\tctrl->cmd_ring->cycle_state;
\tb860_crcr_program(hcor, val_64, trb_64);"""

MEM_ANCHOR = "int xhci_mem_init(struct xhci_ctrl *ctrl, struct xhci_hccr *hccr,"

MAIN_HELPER = r"""/* B860 DIAG MAIN BEGIN */
#define B860_MODE_ADDR	0x2ff00000UL

static u32 b860_usbmode(void)
{
	return *(volatile u32 *)B860_MODE_ADDR;
}
/* B860 DIAG MAIN END */

"""

MAIN_ORIG = """\tif (xhci_start(hcor)) {
\t\txhci_reset(hcor);
\t\treturn -ENODEV;
\t}"""

MAIN_NEW = r"""\tif (xhci_start(hcor)) {
\t\txhci_reset(hcor);
\t\treturn -ENODEV;
\t}

\t/* B860 DIAG MAIN BEGIN */
\tif (b860_usbmode() & 4) {
\t\tu64 v = (u64)(uintptr_t)ctrl->cmd_ring->first_seg->trbs |
\t\t\tctrl->cmd_ring->cycle_state;

\t\txhci_writeq(&hcor->or_crcr, v);
\t\tprintf("B860-CRCR poststart wr=%llx rd=%llx\n",
\t\t       (unsigned long long)v,
\t\t       (unsigned long long)xhci_readq(&hcor->or_crcr));
\t}
\t/* B860 DIAG MAIN END */"""

MAIN_ANCHOR = "static int xhci_lowlevel_init(struct xhci_ctrl *ctrl)"

RING_FN = r"""/* B860 DIAG DUMP BEGIN */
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
	u32 crcr_lo, erdp_lo;
	volatile u32 *cmd;

	caplen = cc[0] & 0xff;
	dboff = cc[0x14 / 4];
	rtsoff = cc[0x18 / 4] & ~0x1fUL;
	op = (volatile u32 *)(B860_HCCR + caplen);
	rt = (volatile u32 *)(B860_HCCR + rtsoff);

	crcr_lo = op[0x18 / 4];
	erdp_lo = rt[0x38 / 4];

	printf("B860-XHCI CAPLEN=%02x DBOFF=%04x RTSOFF=%04x\n",
	       caplen, dboff, rtsoff);
	printf("B860-XHCI USBCMD=%08x USBSTS=%08x CONFIG=%08x\n",
	       op[0x00 / 4], op[0x04 / 4], op[0x38 / 4]);
	printf("B860-XHCI CRCR=%08x%08x DCBAAP=%08x%08x\n",
	       op[0x1c / 4], crcr_lo, op[0x34 / 4], op[0x30 / 4]);
	printf("B860-XHCI ERSTSZ=%08x ERSTBA=%08x%08x ERDP=%08x%08x\n",
	       rt[0x28 / 4], rt[0x34 / 4], rt[0x30 / 4], rt[0x3c / 4], erdp_lo);
	printf("B860-XHCI PORTSC1=%08x PORTSC2=%08x\n",
	       op[0x400 / 4], op[0x410 / 4]);

	if ((crcr_lo & ~0x3fUL) != 0) {
		cmd = (volatile u32 *)(uintptr_t)(crcr_lo & ~0x3fUL);
		printf("B860-CMDTRB %08x %08x %08x %08x\n",
		       cmd[0], cmd[1], cmd[2], cmd[3]);
	} else {
		printf("B860-CMDTRB none\n");
	}

	printf("B860-GLUE R0=%08x R1=%08x R5=%08x PHY0 R0=%08x PHY1 R0=%08x\n",
	       g[0], g[1], g[5], p0[0], p1[0]);
}
/* B860 DIAG DUMP END */

"""

RING_ORIG = """\tprintf("XHCI timeout on event type %d... cannot recover.\\n", expected);
\tBUG();"""

RING_NEW = """\tprintf("XHCI timeout on event type %d... cannot recover.\\n", expected);
\tb860_xhci_dump();
\tBUG();"""

RING_ANCHOR = "union xhci_trb *xhci_wait_for_event(struct xhci_ctrl *ctrl, trb_type expected)"


def tabs(s):
    """The C sources are tab-indented; keep the templates readable by writing
    \\t placeholders and expanding them here (C string literals keep their own
    \\n escapes untouched)."""
    return s.replace("\\t", "\t")


def patch(path, anchor, insert, orig, repl, mark):
    anchor, insert, orig, repl = tabs(anchor), tabs(insert), tabs(orig), tabs(repl)
    src = open(path).read()
    if mark in src:
        print("  %-34s already patched" % path)
        return True
    if anchor not in src:
        print("  FATAL: anchor missing in %s" % path, file=sys.stderr)
        return False
    if orig not in src:
        print("  FATAL: block missing in %s" % path, file=sys.stderr)
        return False
    src = src.replace(anchor, insert + anchor, 1)
    src = src.replace(orig, repl, 1)
    open(path, "w").write(src)
    print("  %-34s patched" % path)
    return True


def main():
    print("patching:")
    ok = patch(MEM, MEM_ANCHOR, MEM_HELPERS, MEM_ORIG, MEM_NEW, MEM_MARK)
    ok &= patch(MAIN, MAIN_ANCHOR, MAIN_HELPER, MAIN_ORIG, MAIN_NEW, MAIN_MARK)
    ok &= patch(RING, RING_ANCHOR, RING_FN, RING_ORIG, RING_NEW, RING_MARK)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
