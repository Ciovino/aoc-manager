"""Runs INSIDE the subprocess: imports solution.py, times each phase, reports JSON events.

Usage: python -m aoc.common <solution.py> <input> [--part N] [--params JSON] [--log-level LEVEL]

Stdlib only on purpose: importing aoc.config here would load .env into the solution's process.
"""
import argparse
import copy
import importlib.util
import inspect
import json
import logging
import os
import sys
import time
import traceback
from pathlib import Path

try:
    import resource
except ImportError:  # not available on every platform
    resource = None


def _redirect_stdout():
    """Keep fd 1 for events and send everything else written to stdout into stderr."""
    events = os.fdopen(os.dup(1), "w", encoding="utf-8")
    # At fd level, so output from C extensions or os.system can't corrupt the event stream
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return events


def _import_solution(path: Path):
    """Import solution.py with its folder and the solutions root on sys.path (for utils)."""
    # Layout is fixed: <root>/YYYY/dayDD/solution.py
    sys.path[:0] = [str(path.parent), str(path.parents[2])]
    spec = importlib.util.spec_from_file_location("solution", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _applicable_params(func, params: dict) -> dict:
    """The params the function accepts by name (all of them if it takes **kwargs)."""
    signature = inspect.signature(func).parameters.values()
    if any(p.kind is p.VAR_KEYWORD for p in signature):
        return dict(params)
    names = {p.name for p in signature if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)}
    return {k: v for k, v in params.items() if k in names}


def _user_traceback(error: BaseException) -> str:
    """Traceback without this module's and importlib's frames, so it points at the solution."""
    frames = [
        f for f in traceback.extract_tb(error.__traceback__)
        if f.filename != __file__ and not f.filename.startswith("<frozen")
    ]
    lines = traceback.format_list(frames) + traceback.format_exception_only(error)
    return "Traceback (most recent call last):\n" + "".join(lines)


def _peak_memory_mb() -> float | None:
    if resource is None:
        return None
    # ru_maxrss is in kilobytes on Linux
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one solution and report JSON events.")
    parser.add_argument("solution", type=Path)
    parser.add_argument("input", type=Path)
    parser.add_argument("--part", type=int, choices=[1, 2], help="only this part (default: both)")
    parser.add_argument("--params", type=json.loads, default={}, help="JSON object of keyword args")
    parser.add_argument("--log-level", default="INFO")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    events = _redirect_stdout()
    logging.basicConfig(stream=sys.stderr, level=args.log_level, format="%(levelname)s: %(message)s")

    def emit(event: str, **data) -> None:
        events.write(json.dumps({"event": event, **data}) + "\n")
        events.flush()

    def timed(phase: str, func, *func_args, **kwargs):
        emit("phase_start", phase=phase)
        start = time.perf_counter()
        result = func(*func_args, **kwargs)
        emit("phase_end", phase=phase, duration=round(time.perf_counter() - start, 6))
        return result

    phase = "import"
    ok = True
    try:
        module = timed(phase, _import_solution, args.solution.resolve())
        phase = "parse"
        with args.input.open(encoding="utf-8") as f:
            data = timed(phase, module.parse_input, f)
        for part in [args.part] if args.part else [1, 2]:
            phase = f"part_{part}"
            func = getattr(module, f"solve_part_{part}")
            part_data = copy.deepcopy(data)  # each part gets untouched data; not timed
            result = timed(phase, func, part_data, **_applicable_params(func, args.params))
            emit("result", part=part, answer=None if result is None else str(result))
    except (Exception, SystemExit) as e:
        ok = False
        emit("error", phase=phase, message=f"{type(e).__name__}: {e}", traceback=_user_traceback(e))

    emit("done", peak_memory_mb=_peak_memory_mb())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
