"""Screens shown on top of the main one: splash, puzzle, help, confirm, token, example, history."""
import tomllib

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import DataTable, Footer, Input, Label, Markdown, Sparkline, Static, TextArea

from aoc import store
from aoc.config import save_session, settings
from aoc.runner import format_duration
from aoc.tui import art
from aoc.tui.art import GOLD, GREEN, RED

SPLASH_SECONDS = 10  # length of the splash animation


class SplashScreen(Screen):
    """A tree that grows, then the title; the lights keep twinkling until a key is pressed."""

    def compose(self) -> ComposeResult:
        yield Static(id="splash")

    def on_mount(self) -> None:
        if settings.animations:
            self.tick = 0
            self.set_interval(SPLASH_SECONDS / art.SPLASH_FRAMES, self._advance)
        else:
            self.tick = art.SPLASH_FRAMES
        self._draw()

    def _draw(self) -> None:
        self.query_one("#splash", Static).update(art.splash_frame(self.tick))

    def _advance(self) -> None:
        # Keeps going after the last frame: the tree is complete, only the lights change
        self.tick += 1
        self._draw()

    def on_key(self, event: events.Key) -> None:
        event.stop()
        self.dismiss()


class AsciiMarkdown(Markdown):
    """Markdown with ASCII list bullets (the stock ones are Unicode)."""

    BULLETS = ["* ", "- ", "+ ", "* ", "- "]


class PuzzleScreen(Screen):
    """puzzle.md rendered as Markdown."""

    BINDINGS = [("escape", "close", "Close"), ("q", "close", "Close")]

    def __init__(self, title: str, markdown: str):
        super().__init__()
        self.puzzle_title = title
        self.markdown = markdown

    def compose(self) -> ComposeResult:
        scroll = VerticalScroll(AsciiMarkdown(self.markdown), id="puzzle")
        scroll.border_title = self.puzzle_title
        yield scroll
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#puzzle").focus()

    def action_close(self) -> None:
        self.dismiss()


HELP = [
    ("up/down  j/k", "move in the day list"),
    ("[  ]", "previous / next year"),
    ("r", "run the real input"),
    ("t", "test: examples, then the real input if they pass"),
    ("s", "submit the next unsolved part (examples first)"),
    ("c  Esc", "cancel the run or the submit countdown"),
    ("d", "download / set up the day from the website"),
    ("f", "refresh puzzle.md and accepted answers"),
    ("e", "add an example"),
    ("p", "view the puzzle"),
    ("h", "history of runs and submissions"),
    ("l", "cycle the log level of the solution"),
    ("T", "set the session token (Shift+t)"),
    ("n", "toggle snowfall"),
    ("?", "this help"),
    ("q", "quit"),
]


class HelpScreen(ModalScreen):
    """The key bindings of the main screen."""

    BINDINGS = [("escape", "close", "Close"), ("q", "close", "Close"),
                ("question_mark", "close", "Close")]

    def compose(self) -> ComposeResult:
        text = Text("Keys\n\n", style=f"bold {GREEN}")
        for keys, action in HELP:
            text.append(f"  {keys:<14}", style=f"bold {GOLD}")
            text.append(f"{action}\n")
        text.append("\nEsc to close", style="dim")
        help_box = Static(text, id="help")
        help_box.border_title = "help"
        yield help_box

    def action_close(self) -> None:
        self.dismiss()


class ConfirmScreen(ModalScreen[bool]):
    """Ask before a request to the website; dismisses with True to go on."""

    BINDINGS = [("y", "answer(True)", "Yes"), ("enter", "answer(True)", "Yes"),
                ("n", "answer(False)", "No"), ("escape", "answer(False)", "No")]

    def __init__(self, title: str, message: str):
        super().__init__()
        self.title_text = title
        self.message = message

    def compose(self) -> ComposeResult:
        text = Text(f"{self.message}\n\n")
        text.append("y", style=f"bold {GOLD}")
        text.append(" / Enter: go     ")
        text.append("n", style=f"bold {GOLD}")
        text.append(" / Esc: cancel")
        box = Static(text, id="confirm", classes="dialog")
        box.border_title = self.title_text
        yield box

    def action_answer(self, yes: bool) -> None:
        self.dismiss(yes)


class TokenScreen(ModalScreen[bool]):
    """Paste a new session cookie; saved to .env. Dismisses with True if saved."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, reason: str = ""):
        super().__init__()
        self.reason = reason

    def compose(self) -> ComposeResult:
        with Vertical(id="token", classes="dialog") as box:
            box.border_title = "session token"
            if self.reason:
                yield Label(Text(self.reason, style=GOLD))
            yield Label("Value of the 'session' cookie of adventofcode.com (saved to .env):")
            yield Input(password=True, id="token-input")
            yield Label(Text("Enter: save     Esc: cancel", style="dim"))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        value = event.value.strip()
        if value:
            save_session(value)
            self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)


class ExampleScreen(ModalScreen[bool]):
    """A new example: its input, the expected answers and optional params."""

    BINDINGS = [Binding("ctrl+s", "save", "Save", priority=True),
                Binding("escape", "cancel", "Cancel", priority=True)]

    def __init__(self, year: int, day: int):
        super().__init__()
        self.year = year
        self.day = day

    def compose(self) -> ComposeResult:
        with Vertical(id="example", classes="dialog") as box:
            box.border_title = f"new example - {self.year} day {self.day}"
            yield Label("Input")
            yield TextArea(id="example-input", soft_wrap=False)
            yield Label("Expected part 1 (empty = not checked)")
            yield Input(id="example-part1")
            yield Label("Expected part 2 (empty = not checked)")
            yield Input(id="example-part2")
            yield Label("Params, inline TOML (e.g. steps = 10, size = 7)")
            yield Input(id="example-params")
            yield Label(id="example-error")
            yield Label(Text("Tab: next field     Ctrl+S: save     Esc: cancel", style="dim"))

    def _error(self, message: str) -> None:
        self.query_one("#example-error", Label).update(Text(message, style=f"bold {RED}"))

    def action_save(self) -> None:
        text = self.query_one("#example-input", TextArea).text
        if not text.strip():
            self._error("the input is empty")
            return
        if text and not text.endswith("\n"):
            text += "\n"  # like a downloaded input
        try:
            params = store.parse_params(self.query_one("#example-params", Input).value)
        except tomllib.TOMLDecodeError:
            self._error("params are not valid inline TOML, e.g. steps = 10, size = 7")
            return
        example = store.add_example(
            self.year, self.day, text,
            part_1=self.query_one("#example-part1", Input).value.strip(),
            part_2=self.query_one("#example-part2", Input).value.strip(),
            params=params,
        )
        self.app.write_log(f"saved example {example.file} to examples.toml", style=GREEN)
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)


def _answer_cell(answer: str | None, accepted: dict | None) -> Text:
    if answer is None:
        return Text("-", style="dim")
    if accepted and accepted["answer"] == answer:
        return Text(f"{answer} *", style=GOLD)
    return Text(answer)


def _total_time(run: dict) -> float:
    return sum(t for t in run["timings"].values() if t is not None)


class HistoryScreen(Screen):
    """The last `history_size` runs, their total time and the submissions of a day."""

    BINDINGS = [("escape", "close", "Close"), ("q", "close", "Close"), ("h", "close", "Close")]

    def __init__(self, year: int, day: int):
        super().__init__()
        self.year = year
        self.day = day

    def compose(self) -> ComposeResult:
        runs = store.recent_runs(self.year, self.day)
        accepted = store.load_answers(self.year, self.day)
        with VerticalScroll(id="history"):
            yield Label(Text(f"Last {len(runs)} runs, oldest first (* = accepted answer)",
                             style=f"bold {GREEN}"))
            table = DataTable(id="runs", cursor_type="row", zebra_stripes=True)
            table.add_columns("time", "hash", "part 1", "part 2", "parse", "p1", "p2", "total", "peak")
            for run in runs:
                peak = run["peak_memory_mb"]
                table.add_row(
                    run["at"][:19].replace("T", " "), run["hash"],
                    _answer_cell(run["answers"]["part_1"], accepted.get("part_1")),
                    _answer_cell(run["answers"]["part_2"], accepted.get("part_2")),
                    format_duration(run["timings"]["parse"]),
                    format_duration(run["timings"]["part_1"]),
                    format_duration(run["timings"]["part_2"]),
                    format_duration(_total_time(run)),
                    f"{peak:.1f} MB" if peak is not None else "-",
                )
            yield table
            yield Label(Text("total run time", style=f"bold {GREEN}"), classes="history-title")
            yield Sparkline([_total_time(run) for run in runs], id="history-times")

            submissions = store.load_history(self.year, self.day)["submissions"]
            yield Label(Text(f"Submissions ({len(submissions)})", style=f"bold {GREEN}"),
                        classes="history-title")
            table = DataTable(id="submissions", cursor_type="row")
            table.add_columns("time", "hash", "part", "answer", "result")
            for sub in submissions:
                result = sub["result"].replace("_", " ")
                style = f"bold {GREEN}" if sub["result"] == "correct" else RED
                table.add_row(sub["at"][:19].replace("T", " "), sub["hash"], str(sub["part"]),
                              sub["answer"], Text(result, style=style))
            yield table
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#history").border_title = f"history - {self.year} day {self.day}"
        self.query_one("#runs").focus()

    def action_close(self) -> None:
        self.dismiss()
