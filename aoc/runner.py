"""Runs a day's solution in a subprocess (aoc/common.py) and turns it into a stream of events.

Events are plain dicts with an "event" key. Besides the child's own events (phase_start,
phase_end, result, error) the runner adds: run_start, start, log, sample, process_end,
warning, example_result, compare and run_end.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import psutil

from aoc import store
from aoc.config import REPO_DIR, settings

SAMPLE_INTERVAL = 0.1  # seconds between CPU/memory samples
KILL_AFTER = 2  # seconds between terminate() and kill() on cancel


def format_duration(seconds: float | None) -> str:
    """Short human duration: 850us, 120ms, 4.21s, 2m 03s."""
    if seconds is None:
        return "-"
    if seconds < 0.001:
        return f"{seconds * 1_000_000:.0f}us"
    if seconds < 1:
        return f"{seconds * 1000:.0f}ms"
    if seconds < 60:
        return f"{seconds:.2f}s"
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}m {secs:02d}s"


# --- Child process ---

def _read_lines(stream, tag: str, lines: queue.Queue) -> None:
    for line in stream:
        lines.put((tag, line.rstrip("\n")))
    lines.put((tag, None))  # end of stream


def _parse_event(line: str) -> dict:
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return {"event": "log", "line": line}
    return event if isinstance(event, dict) and "event" in event else {"event": "log", "line": line}


def _sample(process: psutil.Process | None) -> dict | None:
    if process is None:
        return None
    try:
        with process.oneshot():
            rss_mb = process.memory_info().rss / 2**20
            return {"event": "sample", "cpu": process.cpu_percent(), "rss_mb": rss_mb}
    except psutil.Error:  # the child is exiting
        return None


def _child_events(run: "Run", input_path: Path, parts: list[int], params: dict) -> Iterator[dict]:
    """Run aoc.common on one input and yield its events, logs and metric samples."""
    solution = store.solution_file(run.year, run.day)
    cmd = [sys.executable, "-m", "aoc.common", str(solution), str(input_path),
           "--log-level", run.log_level]
    if len(parts) == 1:
        cmd += ["--part", str(parts[0])]
    if params:
        cmd += ["--params", json.dumps(params)]
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(REPO_DIR), env.get("PYTHONPATH")]))

    # A new session keeps Ctrl+C away from the child: the parent decides how to stop it
    proc = subprocess.Popen(
        cmd, cwd=store.day_dir(run.year, run.day), env=env, text=True, encoding="utf-8",
        errors="replace", stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
    )
    run._proc = proc
    if run.cancelled:  # cancel() arrived while the process was starting
        proc.terminate()
    lines = queue.Queue()
    for stream, tag in ((proc.stdout, "out"), (proc.stderr, "err")):
        threading.Thread(target=_read_lines, args=(stream, tag, lines), daemon=True).start()
    try:
        process = psutil.Process(proc.pid)
    except psutil.Error:
        process = None

    try:
        peak_mb, open_streams, saw_error = 0.0, 2, False
        next_sample = time.monotonic()
        while open_streams:
            try:
                tag, line = lines.get(timeout=SAMPLE_INTERVAL)
                if line is None:
                    open_streams -= 1
                elif tag == "err":
                    yield {"event": "log", "line": line}
                else:
                    event = _parse_event(line)
                    if event["event"] == "done":
                        peak_mb = max(peak_mb, event.get("peak_memory_mb") or 0.0)
                    else:
                        saw_error |= event["event"] == "error"
                        yield event
            except queue.Empty:
                pass
            if time.monotonic() >= next_sample:
                next_sample = time.monotonic() + SAMPLE_INTERVAL
                sample = _sample(process)
                if sample:
                    peak_mb = max(peak_mb, sample["rss_mb"])
                    yield sample

        returncode = proc.wait()
        if returncode != 0 and not saw_error and not run.cancelled:
            yield {"event": "error", "phase": None, "traceback": "",
                   "message": f"solution process exited with code {returncode}"}
        yield {"event": "process_end", "returncode": returncode, "peak_memory_mb": peak_mb or None}
    finally:
        # Covers Ctrl+C in the parent and abandoned generators: never leave a child behind
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        run._proc = None


def _kill_if_alive(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.kill()


# --- A run: examples, then the real input ---

class Run:
    """One run of a day; `events()` drives it and `cancel()` may be called from another thread."""

    def __init__(self, year: int, day: int, part: int | None = None, test: bool = False,
                 log_level: str | None = None):
        self.year = year
        self.day = day
        self.parts = [part] if part else [1, 2]
        self.test = test
        self.log_level = log_level or settings.log_level
        self.cancelled = False
        self._proc: subprocess.Popen | None = None

    def cancel(self) -> None:
        """Stop the running child: terminate now, kill after KILL_AFTER seconds."""
        self.cancelled = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.terminate()
            # A timer instead of wait(), so a TUI calling this never blocks
            timer = threading.Timer(KILL_AFTER, _kill_if_alive, [proc])
            timer.daemon = True
            timer.start()

    def events(self) -> Iterator[dict]:
        """Yield every event of the run, ending with a single run_end."""
        hash = store.solution_hash(self.year, self.day)
        title = store.day_status(self.year, self.day).title
        yield {"event": "run_start", "year": self.year, "day": self.day, "hash": hash, "title": title}

        def end(ok: bool, reason: str | None = None, outcome: dict | None = None,
                recorded: bool = False) -> dict:
            outcome = outcome or {}
            return {
                "event": "run_end", "ok": ok and not self.cancelled, "cancelled": self.cancelled,
                "reason": reason, "hash": hash, "recorded": recorded,
                "answers": outcome.get("answers"), "timings": outcome.get("timings"),
                "peak_memory_mb": outcome.get("peak_memory_mb"),
            }

        if self.test:
            examples_ok = yield from self._examples()
            if not examples_ok:
                yield end(False, None if self.cancelled else "examples failed: real input not run")
                return
            # cancel() may arrive between two children, when there is nothing to terminate
            if self.cancelled:
                yield end(False)
                return

        input_path = store.input_file(self.year, self.day)
        if not input_path.exists():
            yield {"event": "error", "source": "input", "phase": None, "traceback": "",
                   "message": f"input.txt missing: {input_path}"}
            yield end(False)
            return

        outcome = yield from self._run_child(input_path, self.parts, {}, "input")
        if not outcome["failed"]:
            yield from self._compare(outcome["answers"])
        recorded = store.record_run(
            self.year, self.day, hash=hash, answers=outcome["answers"],
            timings=outcome["timings"], peak_memory_mb=outcome["peak_memory_mb"],
            real_input=True, failed=outcome["failed"],
        )
        yield end(not outcome["failed"], outcome=outcome, recorded=recorded)

    def _run_child(self, input_path: Path, parts: list[int], params: dict, source: str):
        """Yield one child's events tagged with `source`; return its answers, timings and peak."""
        answers = {"part_1": None, "part_2": None}
        timings = {"parse": None, "part_1": None, "part_2": None}
        failed, peak = False, None
        yield {"event": "start", "source": source, "parts": parts}
        for event in _child_events(self, input_path, parts, params):
            event["source"] = source
            kind = event["event"]
            if kind == "result":
                answers[f"part_{event['part']}"] = event["answer"]
            elif kind == "phase_end" and event["phase"] in timings:
                timings[event["phase"]] = event["duration"]
            elif kind == "error":
                failed = True
            elif kind == "process_end":
                failed |= event["returncode"] != 0
                if event["peak_memory_mb"] is not None:
                    peak = round(event["peak_memory_mb"], 1)
            yield event
        # A cancelled run is never compared or recorded, even if the child exited cleanly
        failed |= self.cancelled
        return {"answers": answers, "timings": timings, "peak_memory_mb": peak, "failed": failed}

    def _examples(self):
        """Run every example on the parts it checks; return True if all of them pass."""
        all_ok, checked = True, 0
        for example in store.load_examples(self.year, self.day):
            # Only parts with an expected answer: examples for part 1 often break part 2
            expected = {p: getattr(example, f"part_{p}") for p in self.parts}
            expected = {p: answer for p, answer in expected.items() if answer}
            if not expected:
                continue
            checked += 1
            path = store.example_file(self.year, self.day, example)
            if not path.exists():
                yield {"event": "error", "source": example.file, "phase": None, "traceback": "",
                       "message": f"example file missing: {path}"}
                all_ok = False
                continue
            outcome = yield from self._run_child(path, list(expected), example.params, example.file)
            if self.cancelled:
                return False
            if outcome["failed"]:
                all_ok = False
                continue
            for part, want in expected.items():
                actual = outcome["answers"][f"part_{part}"]
                ok = actual == want
                all_ok &= ok
                yield {"event": "example_result", "source": example.file, "part": part,
                       "ok": ok, "expected": want, "actual": actual}
        if not checked:
            yield {"event": "warning", "message": "no examples to check, running the real input"}
        return all_ok

    def _compare(self, answers: dict) -> Iterator[dict]:
        """Free regression check against the accepted answers in answers.json."""
        accepted = store.load_answers(self.year, self.day)
        for part in (1, 2):
            answer = answers[f"part_{part}"]
            known = accepted.get(f"part_{part}")
            if answer is not None and known:
                yield {"event": "compare", "part": part, "match": answer == known["answer"],
                       "accepted": known["answer"]}
