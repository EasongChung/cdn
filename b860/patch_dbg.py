#!/usr/bin/env python3
"""B860 USB bring-up instrumentation for U-Boot v2020.07.

Patches three files:

  drivers/usb/host/xhci-mem.c   - runtime-switchable allocation pool for the
                                  xHCI rings/contexts, and a wrapper around the
                                  Command Ring Control write that reports the
                                  value the driver computed and its read-back.
  drivers/usb/host/xhci.c       - optionally re-program CRCR once the
                                  controller is running.
  drivers/usb/host/xhci-ring.c  - dump xHCI/DWC3/glue/PHY state from inside the
                                  command-timeout path.

Runtime switch word at 0x2ff00000 (`mw.l 0x2ff00000 <bits>` at the console;
plain memory rather than env so it needs no env API and survives usb start):

  bit0 = write CRCR as two 32-bit writes, high half first
  bit1 = ... then also low-half-first, and report
  bit2 = re-program CRCR after xhci_start()
  bit3 = allocate xHCI structures from a low-DRAM bump pool (0x20000000)

Measured on target before this existed: DCBAAP/CONFIG/ERST all take their
values, but CRCR reads back 0 (halted) or 0x8 (running), cannot be changed from
the console with any value or width, and the first command after 'Starting the
controller' never completes.  The driver's own computed value is valid
(trb=7c07d540 val=7c07d541), so either the write is dropped or the controller
cannot fetch from that high DRAM address.
"""

import sys

MEM = "drivers/usb/host/xhci-mem.c"
MAIN = "drivers/usb/host/xhci.c"
RING = "drivers/usb/host/xhci-ring.c"

MODE_MARK = "/* B860 DIAG MODE BEGIN */"
MAIN_MARK = "/* B860 DIAG MAIN BEGIN */"
RING_MARK = "/* B860 DIAG DUMP BEGIN */"

MODE_HELPERS = r"""/* B860 DIAG MODE BEGIN */
#define B860_MODE_ADDR		0x2ff00000UL
#define B860_LOWPOOL_BASE	0x20000000UL
#define B860_LOWPOOL_LIMIT	0x24000000UL

static u32 b860_usbmode(void)
{
	return *(volatile u32 *)B860_MODE_ADDR;
}

/*
 * Bump allocator in low DRAM.  With the normal heap the xHCI rings and device
 * contexts land just below the top of RAM (~0x7c0xxxxx); if the controller's
 * DMA window does not reach that high then every command fetch fails silently.
 */
static void *b860_lowpool(unsigned int size)
{
	static ulong next = B860_LOWPOOL_BASE;
	void *p = (void *)next;

	if (next + size > B860_LOWPOOL_LIMIT) {
		printf("B860-LOWPOOL exhausted at %lx\n", (unsigned long)next);
		return NULL;
	}
	next += size;
	return p;
}
/* B860 DIAG MODE END */

"""

MALLOC_ORIG = "\tptr = memalign(cacheline_size, ALIGN(size, cacheline_size));"

MALLOC_NEW = """\tif (b860_usbmode() & 8) {
\t\tptr = b860_lowpool(ALIGN(size, cacheline_size));
\t\tprintf("B860-MALLOC %x -> %p\\n", size, ptr);
\t} else {
\t\tptr = memalign(cacheline_size, ALIGN(size, cacheline_size));
\t}"""

MALLOC_ANCHOR = "static void *xhci_malloc(unsigned int size)"

CRCR_HELPERS = r"""/* B860 DIAG MEM BEGIN */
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

CRCR_ORIG = """\tval_64 = xhci_readq(&hcor->or_crcr);
\tval_64 = (val_64 & (u64) CMD_RING_RSVD_BITS) |
\t\t(trb_64 & (u64) ~CMD_RING_RSVD_BITS) |
\t\tctrl->cmd_ring->cycle_state;
\txhci_writeq(&hcor->or_crcr, val_64);"""

CRCR_NEW = """\tval_64 = xhci_readq(&hcor->or_crcr);
\tval_64 = (val_64 & (u64) CMD_RING_RSVD_BITS) |
\t\t(trb_64 & (u64) ~CMD_RING_RSVD_BITS) |
\t\tctrl->cmd_ring->cycle_state;
\tb860_crcr_program(hcor, val_64, trb_64);"""

CRCR_ANCHOR = "int xhci_mem_init(struct xhci_ctrl *ctrl, struct xhci_hccr *hccr,"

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
	u32 caplen, rtsoff;
	u32 crcr_lo, erdp_lo;
	volatile u32 *cmd;

	caplen = cc[0] & 0xff;
	rtsoff = cc[0x18 / 4] & ~0x1fUL;
	op = (volatile u32 *)(B860_HCCR + caplen);
	rt = (volatile u32 *)(B860_HCCR + rtsoff);

	crcr_lo = op[0x18 / 4];
	erdp_lo = rt[0x38 / 4];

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
    """Templates are written with \\t placeholders to stay readable; the C
    sources are tab-indented.  C string escapes such as \\n stay untouched."""
    return s.replace("\\t", "\t")


def patch(path, mark, steps):
    src = open(path).read()
    if mark in src:
        print("  %-32s already patched" % path)
        return True
    for kind, a, b in steps:
        if a not in src:
            print("  FATAL: %s missing in %s: %r" % (kind, path, a[:40]),
                  file=sys.stderr)
            return False
        src = src.replace(a, b + a, 1) if kind == "anchor" else src.replace(a, b, 1)
    open(path, "w").write(src)
    print("  %-32s patched" % path)
    return True


def main():
    print("patching:")
    ok = patch(MEM, MODE_MARK, [
        ("anchor", tabs(MALLOC_ANCHOR), tabs(MODE_HELPERS)),
        ("replace", tabs(MALLOC_ORIG), tabs(MALLOC_NEW)),
        ("anchor", tabs(CRCR_ANCHOR), tabs(CRCR_HELPERS)),
        ("replace", tabs(CRCR_ORIG), tabs(CRCR_NEW)),
    ])
    ok &= patch(MAIN, MAIN_MARK, [
        ("anchor", tabs(MAIN_ANCHOR), tabs(MAIN_HELPER)),
        ("replace", tabs(MAIN_ORIG), tabs(MAIN_NEW)),
    ])
    ok &= patch(RING, RING_MARK, [
        ("anchor", tabs(RING_ANCHOR), tabs(RING_FN)),
        ("replace", tabs(RING_ORIG), tabs(RING_NEW)),
    ])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
