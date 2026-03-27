"""
Daemon — run darwin_trader as a background process.

Usage:
    python daemon.py start    — start in background
    python daemon.py stop     — activate kill switch and stop
    python daemon.py status   — show arena status
    python daemon.py logs     — tail the log file
"""

import sys
import os
import subprocess
import signal

DAEMON_DIR = os.path.dirname(os.path.abspath(__file__))
PID_FILE = os.path.join(DAEMON_DIR, "darwin.pid")
LOG_FILE = os.path.join(DAEMON_DIR, "darwin.log")
KILL_SWITCH = os.path.join(DAEMON_DIR, "KILL_SWITCH")


def start():
    if os.path.exists(PID_FILE):
        with open(PID_FILE) as f:
            pid = f.read().strip()
        print(f"[DAEMON] Already running (PID {pid}). Use 'stop' first.")
        return

    # Remove kill switch if present
    if os.path.exists(KILL_SWITCH):
        os.remove(KILL_SWITCH)

    log = open(LOG_FILE, "a")
    proc = subprocess.Popen(
        [sys.executable, os.path.join(DAEMON_DIR, "runner.py")],
        stdout=log,
        stderr=log,
        cwd=DAEMON_DIR,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )

    with open(PID_FILE, "w") as f:
        f.write(str(proc.pid))

    print(f"[DAEMON] Started (PID {proc.pid})")
    print(f"[DAEMON] Logs: {LOG_FILE}")
    print(f"[DAEMON] Stop: python daemon.py stop")


def stop():
    # Activate kill switch first
    with open(KILL_SWITCH, "w") as f:
        f.write("STOPPED BY DAEMON")
    print("[DAEMON] Kill switch activated.")

    if os.path.exists(PID_FILE):
        with open(PID_FILE) as f:
            pid = int(f.read().strip())
        try:
            os.kill(pid, signal.SIGTERM)
            print(f"[DAEMON] Sent SIGTERM to PID {pid}")
        except (ProcessLookupError, OSError):
            print(f"[DAEMON] Process {pid} already dead.")
        os.remove(PID_FILE)
    else:
        print("[DAEMON] No PID file found.")


def status():
    running = False
    if os.path.exists(PID_FILE):
        with open(PID_FILE) as f:
            pid = f.read().strip()
        try:
            os.kill(int(pid), 0)
            running = True
            print(f"[DAEMON] Running (PID {pid})")
        except (ProcessLookupError, OSError):
            print(f"[DAEMON] PID file exists but process {pid} is dead.")
    else:
        print("[DAEMON] Not running.")

    if os.path.exists(KILL_SWITCH):
        print("[DAEMON] KILL SWITCH IS ACTIVE")

    # Show arena status
    sys.path.insert(0, DAEMON_DIR)
    from arena import Arena
    arena = Arena()
    print(arena.status())


def logs():
    if not os.path.exists(LOG_FILE):
        print("[DAEMON] No log file yet.")
        return
    with open(LOG_FILE) as f:
        lines = f.readlines()
    for line in lines[-50:]:
        print(line, end="")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python daemon.py [start|stop|status|logs]")
        sys.exit(1)

    cmd = sys.argv[1]
    if cmd == "start":
        start()
    elif cmd == "stop":
        stop()
    elif cmd == "status":
        status()
    elif cmd == "logs":
        logs()
    else:
        print(f"Unknown command: {cmd}")
