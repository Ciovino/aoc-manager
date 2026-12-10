# AoC Manager

A keyboard-driven terminal UI (with a plain CLI fallback) for the [Advent of Code](https://adventofcode.com/) workflow: download puzzles, scaffold solutions, run them with live metrics, check them against examples, and submit answers safely.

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

```bash
python aoc-manager.py 2025 11 --download         # set up the day: puzzle.md, input.txt, solution.py
python aoc-manager.py 2025 11 --refresh          # re-download puzzle.md, record accepted answers
python aoc-manager.py 2025 11                    # run the real input
python aoc-manager.py 2025 11 --test             # check the examples first, then the real input
python aoc-manager.py 2025 11 --part 2           # only part 2
python aoc-manager.py 2025 11 --log-level DEBUG  # show log(...) lines from the solution
python aoc-manager.py 2025 11 --history          # the last recorded runs
python aoc-manager.py 2025 11 --submit           # examples, real input, then submit the next part
python aoc-manager.py 2025 11 --submit --skip-examples
```

`--download` never overwrites an existing `input.txt` or `solution.py`. `--refresh` is for when
part 2 appears, or on a new machine / older years: it fills `answers.json` with the answers the
website shows as accepted. Running a day that isn't set up offers to download it first.

Solutions run in a subprocess; `print`, `log(...)` and `logging` output is shown live. Ctrl+C
cancels a run. After a run on the real input, each answer is compared with the accepted one in
`answers.json` (`[ OK ]` / `[DIFF]`) and the run is added to `history.local.json` if it gave at
least one answer.

`--submit` picks the lowest part without an accepted answer, always runs the solution again
(examples first unless `--skip-examples`), and sends nothing if the run fails or the answer
was already rejected, or is at or beyond a known "too high" / "too low" for that part. Accepted
answers go to `answers.json`; every submission goes to `history.local.json`. If the website says
to wait, the tool counts down (website wait + `cooldown_margin_seconds`), then runs and submits
again by itself; Ctrl+C cancels the countdown.

Examples live in `examples/examples.toml`, next to their input files:

```toml
[[example]]
file = "1.txt"
part_1 = "142"
part_2 = ""               # empty = this part is not checked (nor run) on this example
params = { steps = 10 }   # optional: passed only to the solve functions that accept them
```

If any example fails or raises, the real input is not run.

## TUI

`python aoc-manager.py` with no arguments, in a terminal, opens the TUI.

| Key | Action |
| --- | --- |
| up/down, `j` `k` | move in the day list |
| `[` `]` | previous / next year |
| `r` / `t` | run the real input / examples first, then the real input |
| `s` | submit the next unsolved part (examples first) |
| `c`, `Esc` | cancel the run or the submit countdown |
| `d` / `f` | download (set up) / refresh the day from the website |
| `e` | add an example |
| `p` / `h` | view the puzzle / history of runs and submissions |
| `l` | cycle the solution's log level |
| `T` | set the session token (saved to `.env`) |
| `n` | toggle snowfall |
| `?` / `q` | help / quit |

Every request to the website is shown in a confirmation dialog first; for a submission the
dialog shows the answer after the run. The one exception: when a submit countdown ends and the
new run gives the answer you already confirmed, it is submitted without asking again. If the
token is missing or expired, the token dialog opens and the action is retried once.

## Be nice to the server

Advent of Code is run by one person on limited infrastructure. This tool only contacts the website when you ask it to (download, refresh, submit), caches everything, never re-downloads an input, waits between requests, honours submit cooldowns, and always sends your `AOC_USER_AGENT` so you can be contacted if something goes wrong. Please keep it that way.
