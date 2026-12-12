"""Manage live worker assignments on the Ceres controller."""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import os
from pathlib import Path
import select
import sqlite3
import sys
import time
from urllib.parse import urlsplit
from uuid import uuid4

from scripts.cluster_hosts import WORKERS

DATABASE = Path(__file__).resolve().parents[1] / "data" / "worker-pools.sqlite3"
POLL_SECONDS = 1.0


def _process_id(pid: int) -> str | None:
    """Distinguish process exits, PID reuse and WSL restarts."""
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        return None if fields[0] == "Z" else f"{boot}/{fields[19]}"
    except (FileNotFoundError, ProcessLookupError):
        return None


def _label(worker):
    endpoints = worker if isinstance(worker, tuple) else (worker,)
    hosts = dict.fromkeys(urlsplit(url).hostname or url for url in endpoints)
    names = {ip: f"{name} ({ip})" for name, ip in WORKERS}
    return " + ".join(names.get(host, host) for host in hosts)


class Assignments:
    """The controller reserves each slot atomically with respect to menu changes."""

    def __init__(self, db, run, workers):
        self.db = db
        self.run = run
        self.slots = {worker: index for index, worker in enumerate(workers)}

    def start(self, worker, task: str) -> bool:
        row = self.db.execute(
            "UPDATE slots SET task=? WHERE run=? AND slot=? AND removed=0",
            (task, self.run, self.slots[worker]),
        )
        return bool(row.rowcount)

    def finish(self, worker, *, offline=False) -> None:
        self.db.execute("UPDATE slots SET task=NULL, offline=? WHERE run=? AND slot=?",
                        (offline, self.run, self.slots[worker]))

    def wait_for_slot(self, worker, task: str) -> None:
        while not self.start(worker, task):
            time.sleep(POLL_SECONDS)

    def retire(self, worker) -> None:
        self.db.execute("DELETE FROM slots WHERE run=? AND slot=?", (self.run, self.slots[worker]))


@contextmanager
def worker_pool(title: str, workers):
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE, isolation_level=None, timeout=15)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS slots (
            run TEXT, slot INTEGER, pid INTEGER, process TEXT, title TEXT, worker TEXT,
            removed INTEGER DEFAULT 0, task TEXT, offline INTEGER DEFAULT 0, PRIMARY KEY (run, slot))""")
        run = uuid4().hex
        pid = os.getpid()
        process = _process_id(pid)
        controls = Assignments(db, run, workers)
        db.execute("BEGIN")
        for old, owner, identity in db.execute("SELECT DISTINCT run,pid,process FROM slots").fetchall():
            if identity and _process_id(owner) != identity:
                db.execute("DELETE FROM slots WHERE run=?", (old,))
        db.executemany("INSERT INTO slots (run,slot,pid,process,title,worker) VALUES (?,?,?,?,?,?)",
                       [(run, slot, pid, process, title, _label(worker)) for worker, slot in controls.slots.items()])
        db.commit()
        try:
            yield controls
        finally:
            db.execute("DELETE FROM slots WHERE run=?", (run,))


def snapshot():
    if not DATABASE.exists():
        return []
    with closing(sqlite3.connect(DATABASE)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT * FROM slots ORDER BY title, pid, slot").fetchall()
        return [row for row in rows if row["process"] and _process_id(row["pid"]) == row["process"]]


def toggle(row) -> bool:
    """A stale menu must never change another run or undo someone else's action."""
    if _process_id(row["pid"]) != row["process"]:
        return False
    with closing(sqlite3.connect(DATABASE, isolation_level=None)) as db:
        result = db.execute("UPDATE slots SET removed=1-removed WHERE run=? AND slot=? AND removed=?",
                            (row["run"], row["slot"], row["removed"]))
        return bool(result.rowcount)


def status(row) -> str:
    if row["removed"]:
        return f"Draining  {row['task']}" if row["task"] else "Removed"
    if row["offline"] and not row["task"]:
        return "Waiting for Ollama"
    return f"Assigned  {row['task']}" if row["task"] else "Assigned"


def display(rows):
    print("\nCluster Workers")
    if not rows:
        print("\nNo running jobs have registered worker controls.")
    previous = None
    for number, row in enumerate(rows, 1):
        if row["run"] != previous:
            print(f"\n{row['title']}  (PID {row['pid']})")
            previous = row["run"]
        print(f"  {number:2}) {row['worker']:<30} {status(row)}")


def watch_drain(row):
    announced = False
    while True:
        current = next((r for r in snapshot() if (r["run"], r["slot"]) == (row["run"], row["slot"])), None)
        if not current or not current["removed"] or not current["task"]:
            return
        if not announced:
            print(f"Draining {current['worker']} ({current['task']}). Press Enter to return to the menu.", flush=True)
            announced = True
        if select.select([sys.stdin], [], [], POLL_SECONDS)[0]:
            sys.stdin.readline()
            return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Show assignments and exit")
    args = parser.parse_args()
    try:
        while True:
            rows = snapshot()
            display(rows)
            if args.once:
                return
            print("\nRemoved workers receive no new work from that job until restored or restarted.")
            choice = input("Number to remove or restore, Enter to refresh, Q to close > ").strip().lower()
            if choice == "q":
                return
            if not choice:
                continue
            if choice not in {str(i) for i in range(1, len(rows) + 1)}:
                print("Choose a listed number.")
                continue
            row = rows[int(choice) - 1]
            action = "Restore" if row["removed"] else "Remove"
            if not row["removed"] and sum(r["run"] == row["run"] and not r["removed"] for r in rows) == 1:
                print("This is the last assigned worker. Remaining work will wait for a restore.")
            if input(f"{action} {row['worker']} for {row['title']}? [y/N] ").strip().lower() not in {"y", "yes"}:
                continue
            if not toggle(row):
                print("The assignment changed. Please check the refreshed list.")
            elif not row["removed"]:
                watch_drain(row)
    except (KeyboardInterrupt, EOFError):
        return
    except (OSError, sqlite3.Error) as exc:
        print(f"Cannot manage worker assignments ({exc})", file=sys.stderr)
        if not args.once:
            input("Press Enter to close. ")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
