"""Manage live worker assignments on the Jupiter coordinator."""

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

from scripts.cluster_hosts import COORDINATOR, WORKERS, on_coordinator

DATABASE = Path(__file__).resolve().parents[1] / "data" / "worker-pools.sqlite3"
POLL_SECONDS = 1.0
MEDIA_POOL = "File imports"
ASK_POOL = "Ask"
ON_DEMAND_POOLS = (MEDIA_POOL, ASK_POOL)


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
    names = {key: f"{name} ({ip})" for name, ip in WORKERS for key in (ip, name.casefold())}
    return " + ".join(names.get(host.casefold(), host) for host in hosts)


def _shared_host(left: str, right: str) -> bool:
    return bool(set(left.split(" + ")).intersection(right.split(" + ")))


class Assignments:
    """The controller reserves each slot atomically with respect to menu changes."""

    def __init__(self, db, run, workers):
        self.db = db
        self.run = run
        self.slots = {worker: index for index, worker in enumerate(workers)}

    def start(self, worker, task: str, *, exclusive: bool = False) -> bool:
        self.db.execute("BEGIN IMMEDIATE")
        with self.db:
            slot = self.slots[worker]
            for title, active, removed in self._peers(worker, self._other_slots()):
                conflict = active if title in ON_DEMAND_POOLS else exclusive and (active or not removed)
                if conflict:
                    return False
            row = self.db.execute(
                "UPDATE slots SET task=? WHERE run=? AND slot=? AND removed=0",
                (task, self.run, slot),
            )
            return bool(row.rowcount)

    def _other_slots(self):
        return self.db.execute(
            "SELECT pid,process,title,task,removed,worker FROM slots WHERE run<>?", (self.run,)
        ).fetchall()

    def _peers(self, worker, rows):
        label = _label(worker)
        return [(title, task, removed) for pid, identity, title, task, removed, other in rows
                if _shared_host(label, other) and identity and _process_id(pid) == identity]

    def reserve_for_ask(self, task: str):
        """Claim an idle host or prevent a single busy host from starting more work."""
        self.db.execute("BEGIN IMMEDIATE")
        with self.db:
            rows = self._other_slots()
            own = dict(self.db.execute("SELECT slot, task FROM slots WHERE run=? AND removed=0", (self.run,)))
            idle, draining = [], []
            for worker, slot in self.slots.items():
                if slot not in own:
                    continue
                peers = self._peers(worker, rows)
                if any(title == ASK_POOL and active for title, active, _ in peers):
                    continue
                jobs = [removed for title, _, removed in peers if title not in ON_DEMAND_POOLS]
                if jobs and all(jobs):
                    continue
                busy = next((active for _, active, _ in peers if active), None)
                (draining if busy else idle).append((worker, busy, bool(jobs)))
            if not (idle or draining):
                self.db.execute("UPDATE slots SET task=NULL WHERE run=?", (self.run,))
                return None
            # Prefer immediate capacity and keep the current drain if no host has become idle.
            worker, busy, assigned = idle[0] if idle else next(
                (item for item in draining if own[self.slots[item[0]]]), draining[0]
            )
            self.db.execute("UPDATE slots SET task=NULL WHERE run=?", (self.run,))
            self.db.execute("UPDATE slots SET task=? WHERE run=? AND slot=?",
                            (f"Waiting for {busy}" if busy else task, self.run, self.slots[worker]))
            return worker, busy, assigned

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
        db.execute("BEGIN IMMEDIATE")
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
        return [row for row in rows if row["process"] and _process_id(row["pid"]) == row["process"]
                and (row["title"] != ASK_POOL or row["task"])]


def toggle(row) -> bool:
    """A stale menu must never change another run or undo someone else's action."""
    if row["title"] == ASK_POOL or _process_id(row["pid"]) != row["process"]:
        return False
    with closing(sqlite3.connect(DATABASE, isolation_level=None)) as db:
        db.execute("BEGIN IMMEDIATE")
        with db:
            if row["removed"] and row["title"] != MEDIA_POOL:
                foreground = db.execute(
                    "SELECT pid,process,worker FROM slots WHERE title IN (?, ?) AND task IS NOT NULL",
                    ON_DEMAND_POOLS,
                )
                if any(_shared_host(row["worker"], worker) and _process_id(pid) == identity
                       for pid, identity, worker in foreground):
                    return False
            result = db.execute("UPDATE slots SET removed=1-removed WHERE run=? AND slot=? AND removed=?",
                                (row["run"], row["slot"], row["removed"]))
            return bool(result.rowcount)


def status(row) -> str:
    if row["title"] == ASK_POOL:
        return row["task"]
    if row["removed"]:
        return f"Draining  {row['task']}" if row["task"] else "Removed"
    if row["offline"] and not row["task"]:
        if row["title"].startswith("Qdrant embeddings"):
            return "Waiting for embedding services"
        return "Waiting for Ollama"
    if row["title"] == MEDIA_POOL and not row["task"]:
        return "Standby"
    return f"Assigned  {row['task']}" if row["task"] else "Assigned"


def display(rows):
    print(f"\nCluster Workers · {COORDINATOR[0]} coordinator")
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
    if not on_coordinator():
        print(f"Open Cluster Workers on {COORDINATOR[0]} to manage the live assignments.", file=sys.stderr)
        return 1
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
            if row["title"] == ASK_POOL:
                print("Ask releases this assignment automatically.")
                continue
            action = "Restore" if row["removed"] else "Remove"
            if not row["removed"] and sum(r["run"] == row["run"] and not r["removed"] for r in rows) == 1:
                print("This is the last assigned worker. Remaining work will wait for a restore.")
            if input(f"{action} {row['worker']} for {row['title']}? [y/N] ").strip().lower() not in {"y", "yes"}:
                continue
            if not toggle(row):
                print("The assignment changed or the worker is reserved for Ask or a file import.")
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
