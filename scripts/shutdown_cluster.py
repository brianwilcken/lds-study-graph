"""Force shutdown of selected Windows inference peers from Jupiter."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import subprocess

from cluster_hosts import COORDINATOR, HOST_KEYS, IDENTITY, SHUTDOWN_WORKERS, on_coordinator, ssh_command


def contact(worker: tuple[str, str], *, check: bool) -> tuple[bool, str]:
    name, address = worker
    if worker not in SHUTDOWN_WORKERS:
        return False, f"{name}   This computer is outside the shutdown roster."
    command = "whoami.exe /priv" if check else "shutdown.exe /s /f /t 5"
    try:
        result = subprocess.run(
            ssh_command(address, command),
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=18,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"{name}   SSH did not confirm the command ({error})"
    if result.returncode:
        detail = (result.stderr or result.stdout).strip() or f"SSH exit code {result.returncode}"
        return False, f"{name}   SSH did not confirm the command ({detail})"
    if check:
        if "SeShutdownPrivilege" not in result.stdout:
            return False, f"{name}   SSH reachable. The account has no shutdown privilege."
        return True, f"{name}   SSH reachable with shutdown privilege."
    return True, f"{name}   Forced shutdown scheduled."


def select_workers() -> tuple[tuple[str, str], ...]:
    all_option = len(SHUTDOWN_WORKERS) + 1
    print(f"Force shutdown cluster workers · {COORDINATOR[0]} coordinator\n")
    for number, (name, address) in enumerate(SHUTDOWN_WORKERS, 1):
        print(f"{number}) {name:<8} {address}")
    print(f"{all_option}) All five inference peers. {COORDINATOR[0]} stays on.")
    print("0) Cancel\n")
    selections = {str(number): (worker,) for number, worker in enumerate(SHUTDOWN_WORKERS, 1)}
    selections[str(all_option)] = SHUTDOWN_WORKERS
    while True:
        choice = input("Select a number [0] ").strip()
        if choice in {"", "0"}:
            return ()
        if choice in selections:
            return selections[choice]
        print(f"Enter a number from 0 to {all_option}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    tests = parser.add_mutually_exclusive_group()
    tests.add_argument("--check", action="store_true", help="Verify SSH and shutdown privilege for all workers")
    tests.add_argument("--preview", action="store_true", help="Show the menu and selection without sending a command")
    args = parser.parse_args()
    try:
        if not args.preview and not on_coordinator():
            print(f"Open Cluster Shutdown on {COORDINATOR[0]}.")
            return 1
        workers = SHUTDOWN_WORKERS if args.check else select_workers()
        if not workers:
            return 0
        names = ", ".join(name for name, _ in workers)
        if args.preview:
            print(f"Selected {names}.")
            return 0
        if not args.check and input(f"Force shutdown on {names}? [y/N] ").strip().casefold() not in {"y", "yes"}:
            return 0
        for path in (IDENTITY, HOST_KEYS):
            if not path.is_file():
                raise FileNotFoundError(f"Missing {path}")
        with ThreadPoolExecutor(max_workers=len(workers)) as pool:
            results = list(pool.map(lambda worker: contact(worker, check=args.check), workers))
        for _, message in results:
            print(message)
        return int(not all(success for success, _ in results))
    except (EOFError, KeyboardInterrupt):
        return 1
    except OSError as error:
        print(f"Shutdown launcher error ({error})")
        return 1
    finally:
        if not (args.check or args.preview):
            try:
                input("\nPress Enter to close. ")
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == "__main__":
    raise SystemExit(main())
