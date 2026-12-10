# AoC Manager

A keyboard-driven terminal UI (with a plain CLI fallback) for the [Advent of Code](https://adventofcode.com/) workflow: download puzzles, scaffold solutions, run them with live metrics, check them against examples, and submit answers safely.

> Work in progress: configuration, calendar rules and the solutions folder are in place;
> downloading, running, submitting and the TUI are coming next.

## Installation

Requires Python 3.11+ on Linux.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configuration

Copy `.env.example` to `.env` and fill in:
- `AOC_SESSION`: your session cookie (browser DevTools -> Storage -> Cookies -> `session`).
- `AOC_USER_AGENT`: who you are, e.g. `github.com/<user>/<repo> by <email>`.

Without them everything local still works; only network actions need them.

Optional overrides go in `config.toml` (gitignored) at the repository root:

```toml
solutions_dir = "solutions"     # relative to this repo, or absolute
history_size = 10               # how many recent runs the history views show
cooldown_margin_seconds = 20    # extra wait added to the website's cooldown
log_level = "INFO"              # default level for solution logs
animations = true               # false on slow terminals
```

The `AOC_DIR` environment variable overrides `solutions_dir`.

## Solutions folder

Solutions live outside the tool's history (`solutions/` is gitignored), so you can `git init` it as your own private repository:

```
solutions/
  .gitignore            # created by the tool: *.local.json, __pycache__/
  utils.py              # shared helpers, copied once, then yours to grow
  2025/
    day11/
      solution.py
      input.txt
      puzzle.md
      examples/
        examples.toml
        1.txt
      answers.json        # accepted answers (synced)
      history.local.json  # runs, submissions, cooldown (this machine only)
```

A new `solution.py` contains only three functions to fill in:

```python
from utils import *


def parse_input(file):
    return file.read().splitlines()


def solve_part_1(data):
    return None


def solve_part_2(data):
    return None
```

`parse_input` receives an open text file; its return value goes to both parts. A part returning `None` counts as not solved yet.

## Usage

Coming soon.

## Be nice to the server

Advent of Code is run by one person on limited infrastructure. This tool only contacts the website when you ask it to (download, refresh, submit), caches everything, never re-downloads an input, waits between requests, honours submit cooldowns, and always sends your `AOC_USER_AGENT` so you can be contacted if something goes wrong. Please keep it that way.
