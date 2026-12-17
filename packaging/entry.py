"""Installed dispatcher. Invoke with Python -I to ignore user imports."""

import sys

sys.path.insert(0, "/usr/libexec/tcv-direct")
entry = sys.argv.pop(1)
if entry == "service":
    from tcv_direct.service import main
elif entry == "cli":
    from tcv_direct.__main__ import main
elif entry == "desktop":
    from tcv_direct.qt_window import main
elif entry == "enroll":
    from tcv_direct.enroll import main
else:
    raise SystemExit("Invalid entry point")
raise SystemExit(main())
