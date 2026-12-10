"""Screens shown on top of the main one: splash, puzzle viewer, help."""
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Center, Middle, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Footer, Markdown, Static

from aoc.config import settings
from aoc.tui import art
from aoc.tui.art import GOLD, GREEN

SPLASH_SECONDS = 10  # length of the splash animation


class SplashScreen(Screen):
    """A tree that grows while its lights twinkle, then the title; stays until a key is pressed."""

    def compose(self) -> ComposeResult:
        with Middle():
            with Center():
                yield Static(id="splash")

    def on_mount(self) -> None:
        if settings.animations:
            self.tick = 0
            self.timer = self.set_interval(SPLASH_SECONDS / art.SPLASH_FRAMES, self._advance)
        else:
            self.tick = art.SPLASH_FRAMES
        self._draw()

    def _draw(self) -> None:
        self.query_one("#splash", Static).update(art.splash_frame(self.tick))

    def _advance(self) -> None:
        self.tick += 1
        self._draw()
        if self.tick >= art.SPLASH_FRAMES:
            self.timer.stop()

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
    ("c  Esc", "cancel the running solution"),
    ("l", "cycle the log level of the solution"),
    ("p", "view the puzzle"),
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
