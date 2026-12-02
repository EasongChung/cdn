#!/usr/bin/env python3
"""B860 GXLX3: make xhci-dwc3 actually power the PHYs on.

U-Boot v2020.07's xhci_dwc3_probe() calls dwc3_setup_phy(), which only does
generic_phy_get_bulk() - it probes the PHY devices but never powers them on.
In Linux the dwc3 core takes care of that, so the U-Boot port silently lost it.

On Meson the USB2 PHY only leaves its bypass state and selects host mode
inside phy_power_on() -> phy_meson_gxl_usb2_set_mode(USB_DR_MODE_HOST).  With
power_on never called, the PHY stays at whatever BL2 left behind
(U2P_R0 = 0x3, DM/DP pulldowns off) and the xHCI controller cannot complete a
single command: "XHCI timeout on event type 33" then BUG in xhci-ring.c.

Injects generic_phy_power_on_bulk() right after dwc3_setup_phy().
Idempotent.
"""
from pathlib import Path
import sys

SRC = Path('drivers/usb/host/xhci-dwc3.c')
MARK = 'B860 GXLX3: power the PHYs on'

OLD = """	ret = dwc3_setup_phy(dev, &plat->phys);
	if (ret && (ret != -ENOTSUPP))
		return ret;
"""

NEW = OLD + """
	/* B860 GXLX3: power the PHYs on.
	 *
	 * dwc3_setup_phy() only probes them; the Meson USB2 PHY leaves its
	 * bypass state and selects host mode inside phy_power_on().  Without
	 * this the controller runs with an unconfigured PHY and every command
	 * times out (xhci-ring.c:476 BUG -> reset_cpu()).
	 */
	ret = generic_phy_power_on_bulk(&plat->phys);
	if (ret)
		return ret;
"""


def main() -> int:
    if not SRC.exists():
        print('ERROR: %s not found' % SRC, file=sys.stderr)
        return 1

    text = SRC.read_text()

    if MARK in text:
        print('xhci-dwc3.c: already patched')
        return 0

    if OLD not in text:
        print('ERROR: dwc3_setup_phy block not in expected form', file=sys.stderr)
        return 1

    text = text.replace(OLD, NEW, 1)
    SRC.write_text(text)
    print('xhci-dwc3.c: added generic_phy_power_on_bulk()')
    return 0


if __name__ == '__main__':
    sys.exit(main())
