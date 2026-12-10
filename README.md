# AoC Manager

A keyboard-driven terminal UI (with a plain CLI fallback) for the [Advent of Code](https://adventofcode.com/) workflow: download puzzles, scaffold solutions, run them with live metrics, check them against examples, and submit answers safely.

## Installation

Requires Python 3.11+ on Linux.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Solutions run with the same Python that runs the tool. If yours need extra libraries (numpy, scipy, ...), list them in `solutions/requirements.txt` and install them in the same environment:

```bash
pip install -r solutions/requirements.txt
```

## Configuration

### `.env` (secrets, never committed)

Copy `.env.example` to `.env` and fill in:

- `AOC_SESSION`: your session cookie (log in to adventofcode.com, then browser DevTools -> Storage -> Cookies -> `session`).
- `AOC_USER_AGENT`: who you are, so the site's author can contact you if your requests cause trouble, e.g. `github.com/<user>/<repo> by <email>`.

Without them everything local still works (browsing, running, examples, history); only the network actions need them. When the cookie expires the TUI opens a token dialog (or press `T` at any time); in the CLI, update `AOC_SESSION` in `.env`.

### `config.toml` (optional, never committed)

Overrides go in `config.toml` at the repository root. Everything is optional; these are the defaults:

```toml
solutions_dir = "solutions"     # relative to this repo, or absolute
history_size = 10               # how many recent runs the history views show
cooldown_margin_seconds = 20    # extra wait added to the website's cooldown
log_level = "INFO"              # default level for solution logs (DEBUG, INFO, WARNING, ERROR)
animations = true               # false on slow terminals
```

The `AOC_DIR` environment variable overrides `solutions_dir`. The file is read once at startup, so restart after changing it. `history_size` only limits what the views show; every run is still recorded.

## Your solutions repository

All your work lives in the solutions folder (`solutions/` by default). This tool's own repository ignores it, so the two never interfere and you can make the folder a separate repository of its own:

```bash
cd solutions
git init
git add .
git commit -m "My Advent of Code solutions"
```

**Keep that repository private.** Advent of Code asks people not to publish puzzle texts or personal puzzle inputs, and `input.txt` and `puzzle.md` are exactly that. If you ever want a public repository, add `input.txt`, `puzzle.md` and `examples/` to its `.gitignore` first; on a new machine, `--download` then fetches them again and never overwrites your `solution.py`.

Layout:

```
solutions/
  .gitignore            # created by the tool: *.local.json, __pycache__/
  utils.py              # shared helpers, copied once, then yours to grow
  requirements.txt      # your own solution dependencies (optional, not managed by the tool)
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

Commit everything except what `.gitignore` already excludes. `answers.json` is part of the repository, so on a new machine you only need to clone it into place and install `solutions/requirements.txt`; `history.local.json` starts empty there. Use `--refresh` when part 2 of a day appears, or for days that have no `answers.json` yet (for example solutions you moved over from another setup).

### Writing a solution

A new `solution.py` contains only three functions to fill in:

```python
# Advent of Code 2025 - Day 11 - Reactor
from utils import *


def parse_input(file):
    return file.read().splitlines()


def solve_part_1(data):
    return None


def solve_part_2(data):
    return None
```

`parse_input` receives an open text file; its return value goes to both parts (each part gets its own copy, so mutating it is safe). A part returning `None` counts as not solved yet. `from utils import *` brings in the common imports and helpers (`log`, `find_numbers`, `defaultdict`, `deque`, `combinations`, ...); edit `utils.py` to add yours. `print`, `log(...)` and `logging` output is shown live in the log panel. Solutions never import anything from the tool.

## CLI

```bash
python aoc-manager.py YEAR DAY [options]
```

| Option | Effect |
| --- | --- |
| (none) | run the real input |
| `--test` | check the examples first; run the real input only if they all pass |
| `--part {1,2}` | run only that part (not with `--submit`) |
| `--log-level LEVEL` | `DEBUG`, `INFO`, `WARNING` or `ERROR`: which solution logs are shown |
| `--download` | set the day up: `puzzle.md`, `input.txt`, `solution.py`, `examples/` |
| `--refresh` | re-download `puzzle.md` and record the accepted answers from the website |
| `--history` | print the last recorded runs |
| `--submit` | run examples and the real input, then submit the next unsolved part |
| `--skip-examples` | with `--submit`: don't check the examples first |

`--download`, `--refresh`, `--history` and `--submit` are mutually exclusive. With no arguments at all, the TUI opens when run in a terminal, and the help is printed otherwise.

Exit codes: `0` success, `1` failure (failed example, solution error, network or token problem, locked day), `2` wrong command line, `130` cancelled with Ctrl+C.

Examples:

```bash
python aoc-manager.py 2025 11 --download         # set up the day
python aoc-manager.py 2025 11                    # run the real input
python aoc-manager.py 2025 11 --test             # examples first, then the real input
python aoc-manager.py 2025 11 --part 2           # only part 2
python aoc-manager.py 2025 11 --log-level DEBUG  # show log(...) lines from the solution
python aoc-manager.py 2025 11 --history          # the last recorded runs
python aoc-manager.py 2025 11 --refresh          # after part 2 unlocks, or on a new setup
python aoc-manager.py 2025 11 --submit
python aoc-manager.py 2025 11 --submit --skip-examples
```

`--download` never overwrites an existing `input.txt` or `solution.py`. Running a day that isn't set up offers to download it first.

Solutions run in a subprocess; Ctrl+C cancels a run. After a run on the real input, each answer is compared with the accepted one in `answers.json` (`[ OK ]` / `[DIFF]`) and the run is added to `history.local.json` if it gave at least one answer.

`--submit` picks the lowest part without an accepted answer, always runs the solution again (examples first unless `--skip-examples`), and sends nothing if the run fails or the answer was already rejected, or is at or beyond a known "too high" / "too low" for that part. Accepted answers go to `answers.json`; every submission goes to `history.local.json`. If the website says to wait, the tool counts down (website wait + `cooldown_margin_seconds`), then runs and submits again by itself; Ctrl+C cancels the countdown. The last day of each year has a free second star that the website gives once everything else is done; the tool never submits it.

### Examples

Examples live in `examples/examples.toml`, next to their input files:

```toml
[[example]]
file = "1.txt"
part_1 = "142"
part_2 = ""               # empty = this part is not checked (nor run) on this example
params = { steps = 10 }   # optional: passed only to the solve functions that accept them
```

Answers are compared as strings. `params` are keyword arguments for `solve_part_1/2`, used for puzzles whose example differs from the real input (say, 10 connections instead of 1000); give the parameter a default in the function and the real input uses it. If any example fails or raises, the real input is not run. Examples are never stored in the history.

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

In dialogs and viewers:

| Where | Keys |
| --- | --- |
| puzzle viewer | `Esc` or `q` closes |
| history | `Esc`, `q` or `h` closes |
| help | `Esc`, `q` or `?` closes |
| confirmation | `y` or `Enter` confirms, `n` or `Esc` declines |
| token dialog | `Esc` cancels |
| add example | `Ctrl+S` saves, `Esc` cancels |

Every request to the website is shown in a confirmation dialog first; for a submission the dialog shows the answer after the run. The one exception: when a submit countdown ends and the new run gives the answer you already confirmed, it is submitted without asking again. If the token is missing or expired, the token dialog opens and the action is retried once.

## Responsible use

This tool automates requests to the Advent of Code website. Please use it responsibly and be aware of the impact it can have on the server. The creator of AoC, Eric Wastl, has asked for caution with automated requests: the infrastructure is run by one person and has limited capacity. Please:

- **Avoid excessive and repetitive requests.** The tool only contacts the website when you ask it to (download, refresh, submit), keeps everything it downloads, never fetches an input twice, and waits at least three seconds between requests. Don't script it into loops or run it against many days at once.
- **Don't ignore the cooldown.** When the website asks you to wait after a wrong answer, the tool records it and counts down before trying again; don't work around it.
- **Keep `AOC_USER_AGENT` accurate,** with real contact information, so the site's author can reach you if something goes wrong.
- **Don't publish puzzle texts or your inputs** (see "Your solutions repository"). Read the [About page](https://adventofcode.com/about) for the event's own rules on automation and sharing.

The fun of Advent of Code depends on everyone's consideration; it keeps the event running smoothly for the whole community.
