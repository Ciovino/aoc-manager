"""Command-line front-end: download, refresh and run a day (examples first if asked), show its history."""
import argparse
import sys

from aoc import puzzle, store
from aoc.client import ClientError, TokenExpired
from aoc.config import days_in_year, is_unlocked, settings, years
from aoc.runner import Run, format_duration

LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR"]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aoc-manager.py",
        description="Advent of Code manager. Without arguments, in a terminal, it opens the TUI.",
    )
    parser.add_argument("year", type=int)
    parser.add_argument("day", type=int)
    parser.add_argument("--test", action="store_true",
                        help="check the examples first, then run the real input if they pass")
    parser.add_argument("--part", type=int, choices=[1, 2], help="run only this part")
    parser.add_argument("--log-level", type=str.upper, choices=LOG_LEVELS, default=settings.log_level,
                        help=f"level of the solution's logs (default: {settings.log_level})")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--download", action="store_true",
                         help="download/set up the day: puzzle.md, input.txt and solution.py if missing")
    actions.add_argument("--refresh", action="store_true",
                         help="re-download puzzle.md and record accepted answers from the website")
    actions.add_argument("--history", action="store_true",
                         help=f"print the last {settings.history_size} recorded runs")
    return parser


def _check_day(year: int, day: int) -> str | None:
    """A message explaining why this day can't be used, or None if it can."""
    available = years()
    if year not in available:
        return f"No Advent of Code event for {year} (available: {available[0]}-{available[-1]})."
    if not 1 <= day <= days_in_year(year):
        return f"{year} has days 1-{days_in_year(year)}."
    if not is_unlocked(year, day):
        return f"{year} day {day} is still locked."
    return None


# --- Website ---

def _network(action, year: int, day: int) -> int:
    """Run a download/refresh action and print what it did; returns the exit code."""
    try:
        for line in action(year, day):
            print(line)
    except TokenExpired:
        print("Session cookie expired or invalid: update AOC_SESSION in .env.", file=sys.stderr)
        return 1
    except ClientError as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ncancelled")
        return 130
    return 0


def _offer_setup(year: int, day: int) -> bool:
    """Ask (only in a terminal) whether to set up a day without solution.py; True if done."""
    hint = f"No solution.py at {store.solution_file(year, day)}: set the day up with --download."
    if not sys.stdin.isatty():
        print(hint, file=sys.stderr)
        return False
    try:
        reply = input(f"{year} day {day} is not set up. Set it up now? "
                      "This downloads the puzzle page and input. [y/N] ")
    except (EOFError, KeyboardInterrupt):
        reply = ""
        print()
    if reply.strip().lower() not in ("y", "yes"):
        print(hint, file=sys.stderr)
        return False
    return _network(puzzle.download_day, year, day) == 0


# --- Running ---

def _indent(text: str, prefix: str = "    ") -> str:
    return "\n".join(prefix + line for line in text.rstrip("\n").splitlines())


def _print_event(event: dict, pending: list | None) -> list | None:
    """Print one runner event as readable lines (metric samples are ignored).

    Logs and events come through different pipes, so their relative order isn't reliable:
    while a child runs, its events are kept in `pending` and printed once it has exited.
    Returns the new `pending` list (None outside a child).
    """
    kind = event["event"]
    source = event.get("source")
    if kind == "run_start":
        title = f" - {event['title']}" if event["title"] else ""
        print(f"{event['year']} day {event['day']:02d}{title}  (hash {event['hash']})")
    elif kind == "start":
        label = "input" if source == "input" else f"example {source}"
        print(f"--- {label}")
        return []
    elif kind == "log":
        print(f"  | {event['line']}")
    elif kind in ("phase_end", "result", "error") and pending is not None:
        pending.append(event)
    elif kind == "process_end":
        _print_child_events(pending or [], source)
        return None
    elif kind == "error":
        _print_error(event)
    elif kind == "warning":
        print(f"warning: {event['message']}")
    elif kind == "example_result":
        if event["ok"]:
            print(f"  part {event['part']}   [ OK ] {event['actual']}")
        else:
            print(f"  part {event['part']}   [FAIL] expected {event['expected']}, got {event['actual']}")
    elif kind == "compare":
        if event["match"]:
            print(f"  part {event['part']}   [ OK ] matches accepted answer")
        else:
            print(f"  part {event['part']}   [DIFF] differs from accepted answer ({event['accepted']})")
    elif kind == "run_end":
        _print_end(event)
    return pending


def _print_error(event: dict) -> None:
    where = f" in {event['phase']}" if event.get("phase") else ""
    print(f"  [ERROR]{where}: {event['message']}")
    if event.get("traceback"):
        print(_indent(event["traceback"]))


def _print_child_events(events: list, source: str) -> None:
    """A finished child: timings and answers (real input only), then its error if any."""
    durations = {e["phase"]: e["duration"] for e in events if e["event"] == "phase_end"}
    if source == "input" and "parse" in durations:
        print(f"  parse    {format_duration(durations['parse'])}")
    for event in events:
        if event["event"] == "result" and source == "input":
            duration = format_duration(durations.get(f"part_{event['part']}"))
            answer = event["answer"] if event["answer"] is not None else "None (not solved yet)"
            print(f"  part {event['part']}   {duration:<8} -> {answer}")
        elif event["event"] == "error":
            _print_error(event)


def _print_end(event: dict) -> None:
    if event["reason"]:
        print(event["reason"])
    if event["cancelled"]:
        print("cancelled")
    if event["peak_memory_mb"] is not None:
        recorded = "run recorded in history" if event["recorded"] else "run not recorded"
        print(f"peak memory {event['peak_memory_mb']:.1f} MB - {recorded}")


def _run(args: argparse.Namespace) -> int:
    run = Run(args.year, args.day, part=args.part, test=args.test, log_level=args.log_level)
    ok, pending = False, None
    try:
        for event in run.events():
            pending = _print_event(event, pending)
            if event["event"] == "run_end":
                ok = event["ok"]
    except KeyboardInterrupt:
        # The runner already killed the child while the exception left its generator
        run.cancel()
        print("\ncancelled")
        return 130
    return 0 if ok else 1


# --- History ---

def _answer_cell(answer: str | None, accepted: dict | None) -> str:
    if answer is None:
        return "-"
    return f"{answer} *" if accepted and accepted["answer"] == answer else answer


def _print_history(year: int, day: int) -> None:
    runs = store.recent_runs(year, day)
    if not runs:
        print(f"No runs recorded yet for {year} day {day:02d}.")
        return
    accepted = store.load_answers(year, day)
    rows = [["time", "hash", "part 1", "part 2", "parse", "p1", "p2", "peak"]]
    for run in runs:
        peak = run["peak_memory_mb"]
        rows.append([
            run["at"][:19].replace("T", " "),
            run["hash"],
            _answer_cell(run["answers"]["part_1"], accepted.get("part_1")),
            _answer_cell(run["answers"]["part_2"], accepted.get("part_2")),
            format_duration(run["timings"]["parse"]),
            format_duration(run["timings"]["part_1"]),
            format_duration(run["timings"]["part_2"]),
            f"{peak:.1f} MB" if peak is not None else "-",
        ])
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    print(f"Last {len(runs)} runs of {year} day {day:02d}, oldest first (* = accepted answer)")
    for row in rows:
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())


def main(argv: list[str] | None = None) -> int:
    """Entry point of the CLI; returns the process exit code."""
    sys.stdout.reconfigure(line_buffering=True)  # live output even when piped
    parser = _parser()
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        parser.print_help()
        return 0
    args = parser.parse_args(argv)

    error = _check_day(args.year, args.day)
    if error:
        print(error, file=sys.stderr)
        return 1
    if args.download:
        return _network(puzzle.download_day, args.year, args.day)
    if args.refresh:
        return _network(puzzle.refresh_day, args.year, args.day)
    if args.history:
        _print_history(args.year, args.day)
        return 0

    if not store.solution_file(args.year, args.day).exists() and not _offer_setup(args.year, args.day):
        return 1
    return _run(args)
