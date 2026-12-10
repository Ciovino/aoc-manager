"""Configuration (.env + config.toml) and Advent of Code calendar rules."""
import logging
import os
import tomllib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv, set_key

log = logging.getLogger(__name__)

REPO_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = REPO_DIR / ".env"
FIRST_YEAR = 2015
# Puzzles unlock at midnight US Eastern, as a fixed offset (no DST in December anyway)
UTC_MINUS_5 = timezone(timedelta(hours=-5))
LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR"]


@dataclass
class Config:
    session: str | None
    user_agent: str | None
    solutions_dir: Path
    history_size: int = 10
    cooldown_margin_seconds: int = 20
    log_level: str = "INFO"
    animations: bool = True


TOML_KEYS = {"solutions_dir", "history_size", "cooldown_margin_seconds", "log_level", "animations"}


def load_config(config_path: Path = REPO_DIR / "config.toml") -> Config:
    """Load secrets from .env and optional overrides from config.toml."""
    load_dotenv(ENV_FILE)

    overrides = {}
    if config_path.exists():
        with config_path.open("rb") as f:
            overrides = tomllib.load(f)
        for key in overrides.keys() - TOML_KEYS:
            log.warning(f"Unknown key '{key}' in {config_path}, ignored")

    if os.environ.get("AOC_DIR"):
        solutions_dir = Path(os.environ["AOC_DIR"]).expanduser().resolve()
    else:
        solutions_dir = Path(overrides.get("solutions_dir", "solutions")).expanduser()
        if not solutions_dir.is_absolute():
            solutions_dir = REPO_DIR / solutions_dir

    return Config(
        session=os.environ.get("AOC_SESSION") or None,
        user_agent=os.environ.get("AOC_USER_AGENT") or None,
        solutions_dir=solutions_dir,
        **{k: v for k, v in overrides.items() if k in TOML_KEYS - {"solutions_dir"}},
    )


# Read once at startup; changing config.toml requires a restart
settings = load_config()


def save_session(value: str) -> None:
    """Store a new session cookie in .env and use it from now on."""
    ENV_FILE.touch(exist_ok=True)
    set_key(ENV_FILE, "AOC_SESSION", value)
    settings.session = value


# --- Calendar ---

def _now(now: datetime | None) -> datetime:
    return now if now is not None else datetime.now(UTC_MINUS_5)


def days_in_year(year: int) -> int:
    """Number of puzzles in a year: 25 until 2024, 12 from 2025."""
    return 25 if year <= 2024 else 12


def is_last_day(year: int, day: int) -> bool:
    """True for the last day of the year, whose part 2 is a free star."""
    return day == days_in_year(year)


def parts(year: int, day: int) -> int:
    """Number of parts that can be submitted (the last day's part 2 is never submitted)."""
    return 1 if is_last_day(year, day) else 2


def unlock_time(year: int, day: int) -> datetime:
    """When the puzzle unlocks: 00:00 UTC-5 on December `day`."""
    return datetime(year, 12, day, tzinfo=UTC_MINUS_5)


def is_unlocked(year: int, day: int, now: datetime | None = None) -> bool:
    """True if the puzzle is already available."""
    return _now(now) >= unlock_time(year, day)


def years(now: datetime | None = None) -> list[int]:
    """All event years; the current one appears once its first day unlocks."""
    now = _now(now).astimezone(UTC_MINUS_5)
    last = now.year if is_unlocked(now.year, 1, now) else now.year - 1
    return list(range(FIRST_YEAR, last + 1))
