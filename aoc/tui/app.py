"""The Textual app: main screen, key bindings, runs in a worker thread."""
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, OptionList, RichLog
from textual.widgets.option_list import Option

from aoc import store
from aoc.config import LOG_LEVELS, days_in_year, is_unlocked, settings, years
from aoc.runner import Run
from aoc.tui.art import GOLD, RED
from aoc.tui.screens import HelpScreen, PuzzleScreen, SplashScreen
from aoc.tui.widgets import DayDetail, LivePanel, YearBar, day_prompt, event_lines

LIGHTS_TICK = 0.5  # seconds between two frames of the header lights
LIVE_TICK = 0.1  # seconds between two redraws of the live panel
LOG_MAX_LINES = 5000
MAIN_ACTIONS = {"cursor_down", "cursor_up", "year", "run", "cancel", "log_level",
                "puzzle", "help", "quit"}


class AocApp(App):
    CSS_PATH = "app.tcss"
    TITLE = "AoC Manager"
    ENABLE_COMMAND_PALETTE = False

    BINDINGS = [
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
        Binding("left_square_bracket", "year(-1)", "Prev year", key_display="["),
        Binding("right_square_bracket", "year(1)", "Next year", key_display="]"),
        Binding("r", "run(False)", "Run"),
        Binding("t", "run(True)", "Test"),
        Binding("c", "cancel", "Cancel"),
        Binding("escape", "cancel", "Cancel", show=False),
        Binding("l", "log_level", "Log level"),
        Binding("p", "puzzle", "Puzzle"),
        Binding("question_mark", "help", "Help", key_display="?"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self):
        super().__init__()
        self.years = years()
        self.year = self.years[-1]
        self.day = max(d for d in range(1, days_in_year(self.year) + 1) if is_unlocked(self.year, d))
        self.log_level = settings.log_level
        self.active_run: Run | None = None
        self.pending: list | None = None

    def compose(self) -> ComposeResult:
        yield YearBar(self.years, self.year, id="years")
        with Horizontal(id="main"):
            days = OptionList(id="days")
            days.border_title = "Days"
            yield days
            with Vertical(id="right"):
                yield DayDetail(id="detail")
                yield LivePanel(id="live")
        log = RichLog(id="log", max_lines=LOG_MAX_LINES, wrap=True)
        log.can_focus = False
        yield log
        yield Footer()

    def on_mount(self) -> None:
        self._update_log_title()
        self._load_year()
        self.query_one("#days").focus()
        if settings.animations:
            self.set_interval(LIGHTS_TICK, self.query_one(YearBar).twinkle)
        self.set_interval(LIVE_TICK, self._tick_live)
        self.push_screen(SplashScreen())

    def on_unmount(self) -> None:
        # A worker thread doesn't close the run's generator: stop the child here
        if self.active_run:
            self.active_run.cancel()

    def check_action(self, action: str, parameters: tuple) -> bool | None:
        """Main-screen keys do nothing while another screen (splash, puzzle, help) is on top."""
        if action in MAIN_ACTIONS:
            return self.screen is self.screen_stack[0]
        return True

    # --- Day list ---

    def _load_year(self) -> None:
        days = self.query_one("#days", OptionList)
        statuses = store.year_status(self.year)
        days.set_options(Option(day_prompt(i, s), id=str(i)) for i, s in enumerate(statuses, 1))
        self.day = min(self.day, len(statuses))
        days.highlighted = self.day - 1
        self.query_one(YearBar).show_year(self.year)
        self._show_day()

    def _show_day(self) -> None:
        self.query_one(DayDetail).show(self.year, self.day)

    def _refresh_day(self) -> None:
        """Redraw the selected day after something changed on disk."""
        days = self.query_one("#days", OptionList)
        status = store.day_status(self.year, self.day)
        days.replace_option_prompt_at_index(self.day - 1, day_prompt(self.day, status))
        self._show_day()

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        self.day = event.option_index + 1
        self._show_day()

    def action_cursor_down(self) -> None:
        self.query_one("#days", OptionList).action_cursor_down()

    def action_cursor_up(self) -> None:
        self.query_one("#days", OptionList).action_cursor_up()

    def action_year(self, step: int) -> None:
        index = self.years.index(self.year) + step
        if 0 <= index < len(self.years):
            self.year = self.years[index]
            self._load_year()

    # --- Log ---

    def write_log(self, line: Text | str, style: str = "") -> None:
        self.query_one("#log", RichLog).write(Text(line, style=style) if isinstance(line, str) else line)

    def _update_log_title(self) -> None:
        # A Text, so "[INFO]" isn't read as markup
        self.query_one("#log").border_title = Text(f"log [{self.log_level}]")

    def action_log_level(self) -> None:
        self.log_level = LOG_LEVELS[(LOG_LEVELS.index(self.log_level) + 1) % len(LOG_LEVELS)]
        self._update_log_title()
        self.write_log(f"log level {self.log_level} (applies to the next run)", style="dim")

    # --- Runs ---

    def action_run(self, test: bool) -> None:
        if self.active_run:
            self.write_log("a solution is already running (c to cancel)", style=GOLD)
            return
        if store.day_status(self.year, self.day).state != "ready":
            self.write_log(f"{self.year} day {self.day}: no solution.py to run", style=GOLD)
            return
        self.active_run = Run(self.year, self.day, test=test, log_level=self.log_level)
        self.pending = None
        live = self.query_one(LivePanel)
        live.start_run()
        live.display = True
        self._run_worker(self.active_run)

    @work(thread=True, exclusive=True, group="run")
    def _run_worker(self, run: Run) -> None:
        events = run.events()
        try:
            for event in events:
                self.call_from_thread(self._on_run_event, event)
        except OSError as e:  # e.g. solution.py deleted while starting
            self.call_from_thread(self.write_log, f"[ERROR] {e}", RED)
        except RuntimeError:  # the app is closing: stop reading
            pass
        finally:
            events.close()  # runs the runner's cleanup, so no child is left behind
            try:
                self.call_from_thread(self._run_finished)
            except RuntimeError:
                pass

    def _on_run_event(self, event: dict) -> None:
        lines, self.pending = event_lines(event, self.pending)
        for line in lines:
            self.write_log(line)
        live = self.query_one(LivePanel)
        kind = event["event"]
        if kind == "start":
            live.start_child(event["source"])
        elif kind == "phase_start":
            live.phase_start(event["phase"])
        elif kind == "phase_end":
            live.phase_end(event["phase"], event["duration"])
        elif kind == "sample":
            live.sample(event["cpu"], event["rss_mb"])

    def _run_finished(self) -> None:
        self.active_run = None
        self.query_one(LivePanel).display = False
        self._refresh_day()

    def _tick_live(self) -> None:
        if self.active_run:
            self.query_one(LivePanel).advance(settings.animations)

    def action_cancel(self) -> None:
        if self.active_run and not self.active_run.cancelled:
            self.write_log("cancelling...", style=GOLD)
            self.active_run.cancel()

    def action_quit(self) -> None:
        if self.active_run:
            self.active_run.cancel()
        self.exit()

    # --- Puzzle, help ---

    def action_puzzle(self) -> None:
        path = store.puzzle_file(self.year, self.day)
        if not path.exists():
            self.write_log(f"{self.year} day {self.day}: no puzzle.md yet", style=GOLD)
            return
        title = f"{self.year} day {self.day}"
        self.push_screen(PuzzleScreen(title, path.read_text(encoding="utf-8")))

    def action_help(self) -> None:
        self.push_screen(HelpScreen())
