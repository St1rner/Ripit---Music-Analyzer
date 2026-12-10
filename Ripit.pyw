"""Double-click to run Ripit (from the source code in the app folder).

.pyw files open without a black console window on Windows. On Mac/Linux, run
`python3 Ripit.pyw`. Prefer a ready-made app? Download it from the repo's
Releases page instead - no Python needed.
"""
import os
import sys

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app")
sys.path.insert(0, APP)

from run import main  # noqa: E402

main()
