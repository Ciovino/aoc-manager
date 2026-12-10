"""Widgets of the main screen and the runner event -> log line formatting."""
import time
from collections import deque

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Sparkline, Static

from aoc import store
from aoc.config import is_last_day, unlock_time
from aoc.runner import format_duration
from aoc.submit import Countdown
from aoc.tui import art
from aoc.tui.art import GOLD, GREEN, RED, SILVER

TITLE_WIDTH = 18  # characters of the puzzle title shown in the day list
PHASES = {"parse": "parse", "part_1": "p1", "part_2": "p2"}


def stars_text(stars: int) -> Text:
    """'**' in gold, '*' in silver, nothing for no stars."""
    if stars == 2:
        return Text("**", style=f"bold {GOLD}")
    if stars == 1:
        return Text("*", style=f"bold {SILVER}")
    return Text("")


def day_prompt(day: int, status: store.DayStatus, burst: Text | None = None) -> Text:
    """One line of the day list: number, title, stars (or a star-burst frame in their place)."""
    if status.state == "locked":
        return Text(f"{day:2d} locked", style="dim")
    title = status.title or ("not set up" if status.state == "available" else "")
    if len(title) > TITLE_WIDTH:
        title = title[: TITLE_WIDTH - 2] + ".."
    style = "" if status.state == "ready" else "dim"
    text = Text(f"{day:2d} {title:<{TITLE_WIDTH}} ", style=style)
    text.append_text(burst if burst is not None else stars_text(status.stars))
    if status.input_missing:
        text.append(" !", style=f"bold {RED}")
    return text


# --- Header ---

class YearBar(Static):
    """Year tabs on the left, twinkling lights on the right."""

    def __init__(self, years: list[int], year: int, **kwargs):
        super().__init__(**kwargs)
        self.years = years
        self.year = year
        self.tick = 0

    def show_year(self, year: int) -> None:
        self.year = year
        self.refresh()

    def twinkle(self) -> None:
        self.tick += 1
        self.refresh()

    def render(self) -> Text:
        lights = art.lights_frame(self.tick)
        room = max(self.size.width - len(lights) - 2, 6)
        # Show a window of years around the selected one when they don't all fit
        fits = max(room // 7, 1)
        index = self.years.index(self.year)
        start = max(0, min(index - fits // 2, len(self.years) - fits))
        text = Text(" ")
        if start > 0:
            text.append("..  ", style="dim")
        for year in self.years[start : start + fits]:
            if year == self.year:
                text.append(f"[{year}]", style=f"bold {GOLD}")
            else:
                text.append(f" {year} ", style=GREEN)
            text.append(" ")
        if start + fits < len(self.years):
            text.append("..", style="dim")
        text.pad_right(self.size.width - len(text) - len(lights) - 1)
        text.append_text(lights)
        return text


# --- Detail panel ---

def _timings(run: dict) -> str:
    return "  ".join(f"{label} {format_duration(run['timings'][phase])}"
                     for phase, label in PHASES.items() if run["timings"][phase] is not None)


def _answer(answer: str | None, accepted: dict | None) -> Text:
    if answer is None:
        return Text("-", style="dim")
    if accepted and accepted["answer"] == answer:
        return Text(f"{answer} *", style=GOLD)
    return Text(answer)


def _vs_prev(runs: list[dict]) -> str | None:
    """Timings of the last run against the most recent run of different code."""
    last = runs[-1]
    prev = next((r for r in reversed(runs[:-1]) if r["hash"] != last["hash"]), None)
    if prev is None:
        return None
    changes = [
        f"{label} {format_duration(prev['timings'][phase])} -> {format_duration(last['timings'][phase])}"
        for phase, label in PHASES.items()
        if prev["timings"][phase] is not None and last["timings"][phase] is not None
    ]
    return "   ".join(changes) or None


class DayDetail(Static):
    """Everything known locally about the selected day."""

    def show(self, year: int, day: int) -> None:
        self.update(self._render_day(year, day))

    def _render_day(self, year: int, day: int) -> Text:
        status = store.day_status(year, day)
        text = Text(f"Day {day}", style=f"bold {GREEN}")
        if status.title:
            text.append(f" - {status.title}", style=f"bold {GREEN}")
        text.append("   ")
        text.append_text(stars_text(status.stars))
        text.append("\n\n")

        if status.state == "locked":
            when = unlock_time(year, day).astimezone().strftime("%Y-%m-%d %H:%M")
            text.append(f"locked: unlocks {when} (local time)", style="dim")
            return text
        if status.state == "available":
            text.append(f"not set up yet: no {store.solution_file(year, day)}", style="dim")
            return text

        text.append("input ")
        if status.input_missing:
            text.append("[MISSING]", style=f"bold {RED}")
        else:
            text.append("[ OK ]", style=GREEN)
        text.append(f"   examples {len(store.load_examples(year, day))}")
        text.append(f"   hash {store.solution_hash(year, day)}\n")

        accepted = store.load_answers(year, day)
        text.append("accepted  ")
        for part in (1, 2):
            known = accepted.get(f"part_{part}")
            text.append(f"p{part} ")
            if known:
                text.append(known["answer"], style=GOLD)
            elif part == 2 and is_last_day(year, day):
                text.append("free star", style="dim")
            else:
                text.append("-", style="dim")
            text.append("  ")
        text.append("\n")

        runs = store.recent_runs(year, day)
        if not runs:
            text.append("\nno runs recorded yet", style="dim")
            return text
        last = runs[-1]
        text.append(f"\nlast run  {_timings(last)}")
        if last["peak_memory_mb"] is not None:
            text.append(f"   peak {last['peak_memory_mb']:.1f} MB")
        text.append("\nanswers   p1 ")
        text.append_text(_answer(last["answers"]["part_1"], accepted.get("part_1")))
        text.append("  p2 ")
        text.append_text(_answer(last["answers"]["part_2"], accepted.get("part_2")))
        vs_prev = _vs_prev(runs)
        if vs_prev:
            text.append(f"\nvs prev   {vs_prev}")
        return text


# --- Live panel ---

class LivePanel(Vertical):
    """Spinner, phase timers and CPU/memory of the running solution."""

    def compose(self) -> ComposeResult:
        yield Static(id="live-status")
        yield Sparkline([], id="rss")

    def start_run(self) -> None:
        self.tick = 0
        self.rss_samples = deque(maxlen=60)
        self.peak = None
        self.query_one("#rss", Sparkline).data = []
        self.start_child("")

    def start_child(self, source: str) -> None:
        self.source = source
        self.phase = None
        self.phase_started = time.monotonic()
        self.durations = {}
        self.cpu = None
        self.rss = None
        self.redraw()

    def phase_start(self, phase: str) -> None:
        self.phase = phase
        self.phase_started = time.monotonic()
        self.redraw()

    def phase_end(self, phase: str, duration: float) -> None:
        self.durations[phase] = duration
        self.phase = None
        self.redraw()

    def sample(self, cpu: float, rss_mb: float) -> None:
        self.cpu, self.rss = cpu, rss_mb
        self.rss_samples.append(rss_mb)
        self.peak = max(self.peak or 0.0, rss_mb)
        self.query_one("#rss", Sparkline).data = list(self.rss_samples)

    def advance(self, animate: bool) -> None:
        """Called by a timer: turns the spinner and updates the running phase timer."""
        if animate:
            self.tick += 1
        self.redraw()

    def redraw(self) -> None:
        text = art.spinner_frame(self.tick)
        label = "input" if self.source == "input" else f"example {self.source}" if self.source else ""
        text.append(f"  running {label}", style=f"bold {GREEN}")
        if self.phase:
            elapsed = time.monotonic() - self.phase_started
            text.append(f"   {PHASES.get(self.phase, self.phase)} {format_duration(elapsed)}")
        done = "  ".join(f"{PHASES.get(p, p)} {format_duration(d)}" for p, d in self.durations.items())
        text.append(f"\n{done or ' '}\n")
        cpu = f"{self.cpu:.0f}%" if self.cpu is not None else "-"
        rss = f"{self.rss:.1f} MB" if self.rss is not None else "-"
        peak = f"{self.peak:.1f} MB" if self.peak is not None else "-"
        text.append(f"CPU {cpu}   RSS {rss}   peak {peak}", style="dim")
        self.query_one("#live-status", Static).update(text)


# --- Countdown, snow, banner ---

class CountdownPanel(Static):
    """Time left before a submission is retried, in big digits when animations are on."""

    def show(self, countdown: Countdown, year: int, day: int, animate: bool) -> None:
        text = Text(f"{year} day {day}: submit cooldown\n\n", style=f"bold {GREEN}")
        if animate:
            text.append_text(art.countdown_digits(countdown.remaining()))
            text.append("\n\n")
        text.append(countdown.label(), style=f"bold {GOLD}")
        text.append("   then submitting again (c to cancel)", style="dim")
        self.update(text)


class SnowField(Static):
    """Snow falling in the empty part of the right column."""

    tick = 0

    def advance(self) -> None:
        self.tick += 1
        self.refresh()

    def render(self) -> Text:
        return art.snow_frame(self.tick, self.size.width, self.size.height)


class Banner(Static):
    """A one-line message above the detail panel, e.g. a new star."""


# --- Log lines ---

def _error_lines(event: dict) -> list[Text]:
    where = f" in {event['phase']}" if event.get("phase") else ""
    lines = [Text(f"  [ERROR]{where}: {event['message']}", style=f"bold {RED}")]
    for line in (event.get("traceback") or "").rstrip("\n").splitlines():
        lines.append(Text(f"    {line}", style=RED))
    return lines


def _child_lines(events: list, source: str) -> list[Text]:
    """A finished child: timings and answers (real input only), then its error if any."""
    lines = []
    durations = {e["phase"]: e["duration"] for e in events if e["event"] == "phase_end"}
    if source == "input" and "parse" in durations:
        lines.append(Text(f"  parse    {format_duration(durations['parse'])}"))
    for event in events:
        if event["event"] == "result" and source == "input":
            duration = format_duration(durations.get(f"part_{event['part']}"))
            line = Text(f"  part {event['part']}   {duration:<8} -> ")
            if event["answer"] is None:
                line.append("None (not solved yet)", style="dim")
            else:
                line.append(event["answer"], style=f"bold {GOLD}")
            lines.append(line)
        elif event["event"] == "error":
            lines += _error_lines(event)
    return lines


def event_lines(event: dict, pending: list | None) -> tuple[list[Text], list | None]:
    """Log lines for one runner event, and the new `pending` list.

    As in the CLI, a child's results and errors are held back until it exits, because logs
    and events come through different pipes and their relative order isn't reliable.
    """
    kind = event["event"]
    source = event.get("source")
    if kind == "run_start":
        title = f" - {event['title']}" if event["title"] else ""
        return [Text(f"{event['year']} day {event['day']:02d}{title}  (hash {event['hash']})",
                     style=f"bold {GREEN}")], pending
    if kind == "start":
        label = "input" if source == "input" else f"example {source}"
        return [Text(f"--- {label}", style=GREEN)], []
    if kind == "log":
        line = Text("  | ", style="dim")
        line.append(event["line"])
        return [line], pending
    if kind in ("phase_end", "result", "error") and pending is not None:
        pending.append(event)
        return [], pending
    if kind == "process_end":
        return _child_lines(pending or [], source), None
    if kind == "error":
        return _error_lines(event), pending
    if kind == "warning":
        return [Text(f"warning: {event['message']}", style=GOLD)], pending
    if kind == "example_result":
        line = Text(f"  part {event['part']}   ")
        if event["ok"]:
            line.append("[ OK ]", style=f"bold {GREEN}")
            line.append(f" {event['actual']}")
        else:
            line.append("[FAIL]", style=f"bold {RED}")
            line.append(f" expected {event['expected']}, got {event['actual']}")
        return [line], pending
    if kind == "compare":
        line = Text(f"  part {event['part']}   ")
        if event["match"]:
            line.append("[ OK ]", style=f"bold {GREEN}")
            line.append(" matches accepted answer")
        else:
            line.append("[DIFF]", style=f"bold {GOLD}")
            line.append(f" differs from accepted answer ({event['accepted']})")
        return [line], pending
    if kind == "run_end":
        lines = []
        if event["reason"]:
            lines.append(Text(event["reason"], style=RED))
        if event["cancelled"]:
            lines.append(Text("cancelled", style=GOLD))
        if event["peak_memory_mb"] is not None:
            recorded = "run recorded in history" if event["recorded"] else "run not recorded"
            lines.append(Text(f"peak memory {event['peak_memory_mb']:.1f} MB - {recorded}", style="dim"))
        return lines, pending
    return [], pending


def submit_event_lines(event: dict) -> list[Text]:
    """Log lines for the submit flow's own events (run events go through event_lines)."""
    kind = event["event"]
    if kind == "submit_start" and event["part"]:
        return [Text(f"submit {event['year']} day {event['day']:02d} part {event['part']}",
                     style=f"bold {GREEN}")]
    if kind == "info":
        return [Text(event["message"], style="dim")]
    if kind == "cooldown":
        until = event["countdown"].website_until.strftime("%H:%M:%S")
        return [Text(f"website cooldown until {until}, then submitting automatically (c to cancel)",
                     style=GOLD)]
    if kind == "guardrail":
        line = Text("[BLOCKED]", style=f"bold {RED}")
        line.append(f" {event['message']}")
        return [line]
    if kind == "submitting":
        return [Text(f"submitting part {event['part']}: {event['answer']}", style=f"bold {GOLD}")]
    if kind == "response":
        result = event["result"]
        if result == "correct":
            return [Text(f"[ OK ] correct! part {event['part']} accepted", style=f"bold {GREEN}")]
        if result in ("too_high", "too_low"):
            return [Text(f"[FAIL] wrong: {result.replace('_', ' ')}", style=f"bold {RED}")]
        if result == "wrong":
            return [Text("[FAIL] wrong answer", style=f"bold {RED}")]
        if result == "too_recent":
            return [Text("website: answer given too recently, not judged", style=GOLD)]
    if kind == "submit_end" and event["message"] and event["result"] != "cooldown":
        return [Text(event["message"], style=GREEN if event["ok"] else GOLD)]
    return []
