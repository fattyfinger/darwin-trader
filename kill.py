"""Emergency kill switch. Run this to halt all trading immediately."""

import os
import sys

KILL_SWITCH_PATH = os.path.join(os.path.dirname(__file__), "KILL_SWITCH")

if len(sys.argv) > 1 and sys.argv[1] == "off":
    if os.path.exists(KILL_SWITCH_PATH):
        os.remove(KILL_SWITCH_PATH)
        print("[KILL] Kill switch DEACTIVATED. Trading can resume.")
    else:
        print("[KILL] Kill switch was not active.")
else:
    with open(KILL_SWITCH_PATH, "w") as f:
        f.write(f"KILLED AT {__import__('time').strftime('%Y-%m-%d %H:%M:%S')}")
    print("[KILL] KILL SWITCH ACTIVATED. All trading halted.")
    print("[KILL] Run 'python kill.py off' to resume.")
