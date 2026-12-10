"""Everything on disk: paths, day status, answers, history, examples, new days."""
import hashlib
import json
import re
import shutil
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from string import Template

import tomli_w

from aoc.config import REPO_DIR, days_in_year, is_last_day, is_unlocked, settings

TEMPLATES_DIR = REPO_DIR / "templates"
SOLUTIONS_GITIGNORE = "*.local.json\n__pycache__/\n"


# --- Paths ---

def day_dir(year: int, day: int) -> Path:
    """Folder of one puzzle: <solutions>/YYYY/dayDD."""
    return settings.solutions_dir / str(year) / f"day{day:02d}"


def solution_file(year: int, day: int) -> Path:
    return day_dir(year, day) / "solution.py"


def input_file(year: int, day: int) -> Path:
    return day_dir(year, day) / "input.txt"


def puzzle_file(year: int, day: int) -> Path:
    return day_dir(year, day) / "puzzle.md"


def _answers_file(year: int, day: int) -> Path:
    return day_dir(year, day) / "answers.json"


def _history_file(year: int, day: int) -> Path:
    return day_dir(year, day) / "history.local.json"


def _examples_dir(year: int, day: int) -> Path:
    return day_dir(year, day) / "examples"


def _examples_file(year: int, day: int) -> Path:
    return _examples_dir(year, day) / "examples.toml"


# --- Helpers ---

def _now_iso() -> str:
    """Current local time with its UTC offset, e.g. 2026-12-11T06:04:12+01:00."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _read_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


# --- Creating days ---

def ensure_solutions_root() -> None:
    """Create the solutions folder with its .gitignore and utils.py, never overwriting."""
    root = settings.solutions_dir
    root.mkdir(parents=True, exist_ok=True)
    gitignore = root / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(SOLUTIONS_GITIGNORE, encoding="utf-8")
    utils = root / "utils.py"
    if not utils.exists():
        shutil.copyfile(TEMPLATES_DIR / "utils.py", utils)


def create_day(year: int, day: int, title: str) -> Path:
    """Create a day folder with solution.py and an empty examples.toml, keeping existing files."""
    ensure_solutions_root()
    folder = day_dir(year, day)
    folder.mkdir(parents=True, exist_ok=True)

    solution = solution_file(year, day)
    if not solution.exists():
        template = Template((TEMPLATES_DIR / "solution.py").read_text(encoding="utf-8"))
        text = template.safe_substitute(year=year, day=f"{day:02d}", title=title)
        solution.write_text(text, encoding="utf-8")

    examples = _examples_file(year, day)
    if not examples.exists():
        examples.parent.mkdir(parents=True, exist_ok=True)
        examples.touch()
    return folder


def save_puzzle(year: int, day: int, markdown: str) -> None:
    """Write (or rewrite) puzzle.md."""
    path = puzzle_file(year, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")


def save_input(year: int, day: int, text: str) -> None:
    """Write input.txt exactly as downloaded."""
    path = input_file(year, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def solution_hash(year: int, day: int) -> str:
    """First 10 hex chars of the SHA-256 of solution.py: a lightweight commit id."""
    return hashlib.sha256(solution_file(year, day).read_bytes()).hexdigest()[:10]


# --- Day status ---

@dataclass
class DayStatus:
    state: str  # "locked", "available" or "ready"
    stars: int
    input_missing: bool
    title: str | None


def _accepted_parts(year: int, day: int) -> int:
    answers = load_answers(year, day)
    return sum(1 for part in ("part_1", "part_2") if answers.get(part))


def _title(year: int, day: int) -> str | None:
    path = puzzle_file(year, day)
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as f:
        match = re.match(r"# Day \d+: (.+)", f.readline())
    return match.group(1).strip() if match else None


def day_status(year: int, day: int, now: datetime | None = None) -> DayStatus:
    """Status of a day derived only from the file system."""
    if not is_unlocked(year, day, now):
        return DayStatus("locked", 0, False, None)

    stars = _accepted_parts(year, day)
    # The last day's second star is free once every other star is collected
    if is_last_day(year, day) and stars == 1:
        others = range(1, days_in_year(year))
        if all(_accepted_parts(year, d) == 2 for d in others):
            stars = 2

    ready = solution_file(year, day).exists()
    return DayStatus(
        state="ready" if ready else "available",
        stars=stars,
        input_missing=ready and not input_file(year, day).exists(),
        title=_title(year, day),
    )


def year_status(year: int, now: datetime | None = None) -> list[DayStatus]:
    """Status of every day of a year, day 1 first."""
    return [day_status(year, day, now) for day in range(1, days_in_year(year) + 1)]


# --- answers.json ---

def load_answers(year: int, day: int) -> dict:
    """Accepted answers: {"part_1": {...} | None, "part_2": {...} | None}."""
    return _read_json(_answers_file(year, day), {"part_1": None, "part_2": None})


def save_answer(year: int, day: int, part: int, answer: str, hash: str | None) -> None:
    """Record an accepted answer for one part, keeping the other part."""
    answers = load_answers(year, day)
    answers[f"part_{part}"] = {"answer": answer, "submitted_at": _now_iso(), "hash": hash}
    _write_json(_answers_file(year, day), answers)


# --- history.local.json ---

def load_history(year: int, day: int) -> dict:
    """Machine-local runs, submissions and cooldown of a day."""
    default = {"runs": [], "submissions": [], "cooldown_until": None}
    return _read_json(_history_file(year, day), default)


def record_run(
    year: int,
    day: int,
    *,
    hash: str,
    answers: dict,
    timings: dict,
    peak_memory_mb: float | None,
    real_input: bool,
    failed: bool,
) -> bool:
    """Append a run if it qualifies (real input, no exception, some answer); return True if recorded."""
    if not real_input or failed or all(a is None for a in answers.values()):
        return False
    history = load_history(year, day)
    history["runs"].append({
        "hash": hash,
        "at": _now_iso(),
        "answers": answers,
        "timings": timings,
        "peak_memory_mb": peak_memory_mb,
    })
    _write_json(_history_file(year, day), history)
    return True


def recent_runs(year: int, day: int, n: int | None = None) -> list[dict]:
    """The last `n` runs (default: history_size), oldest first."""
    n = settings.history_size if n is None else n
    return load_history(year, day)["runs"][-n:] if n > 0 else []


def record_submission(year: int, day: int, hash: str, part: int, answer: str, result: str) -> None:
    """Append a submission and its result (correct, too_high, too_low, wrong)."""
    history = load_history(year, day)
    history["submissions"].append(
        {"hash": hash, "at": _now_iso(), "part": part, "answer": answer, "result": result}
    )
    _write_json(_history_file(year, day), history)


def get_cooldown(year: int, day: int) -> datetime | None:
    """When the website will accept answers again for this day, if known."""
    until = load_history(year, day)["cooldown_until"]
    return datetime.fromisoformat(until) if until else None


def set_cooldown(year: int, day: int, until: datetime | None) -> None:
    """Store (or clear) the cooldown; `until` must be timezone-aware."""
    history = load_history(year, day)
    history["cooldown_until"] = until.isoformat(timespec="seconds") if until else None
    _write_json(_history_file(year, day), history)


# --- examples/examples.toml ---

@dataclass
class Example:
    file: str
    part_1: str = ""  # "" means not checked
    part_2: str = ""
    params: dict = field(default_factory=dict)


def load_examples(year: int, day: int) -> list[Example]:
    """Examples listed in examples.toml (none if the file is missing or empty)."""
    path = _examples_file(year, day)
    if not path.exists():
        return []
    with path.open("rb") as f:
        entries = tomllib.load(f).get("example", [])
    return [
        Example(
            file=e["file"],
            part_1=str(e.get("part_1", "")),
            part_2=str(e.get("part_2", "")),
            params=e.get("params", {}),
        )
        for e in entries
    ]


def parse_params(text: str) -> dict:
    """Example params written as inline TOML, e.g. "steps = 10, size = 7"."""
    text = text.strip().strip("{}").strip()
    return tomllib.loads(f"p = {{ {text} }}")["p"] if text else {}


def example_file(year: int, day: int, example: Example) -> Path:
    return _examples_dir(year, day) / example.file


def add_example(
    year: int,
    day: int,
    input_text: str,
    part_1: str = "",
    part_2: str = "",
    params: dict | None = None,
) -> Example:
    """Save the input as examples/N.txt and append its entry to examples.toml."""
    folder = _examples_dir(year, day)
    folder.mkdir(parents=True, exist_ok=True)
    taken = [int(p.stem) for p in folder.glob("*.txt") if p.stem.isdigit()]
    example = Example(f"{max(taken, default=0) + 1}.txt", part_1, part_2, params or {})
    (folder / example.file).write_text(input_text, encoding="utf-8")

    # Append one [[example]] table instead of rewriting the file, so comments written by
    # hand survive. tomli-w would dump a list of tables as a single `example = [...]` key,
    # which can't be appended twice, so the table headers are written here.
    text = "[[example]]\n" + tomli_w.dumps({"file": example.file, "part_1": part_1, "part_2": part_2})
    if example.params:
        text += "[example.params]\n" + tomli_w.dumps(example.params)
    path = _examples_file(year, day)
    prefix = "\n" if path.exists() and path.stat().st_size > 0 else ""
    with path.open("a", encoding="utf-8") as f:
        f.write(prefix + text)
    return example
