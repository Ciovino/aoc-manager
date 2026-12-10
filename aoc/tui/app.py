"""The Textual app: main screen, key bindings, runs and network calls in worker threads."""
import threading

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.timer import Timer
from textual.widgets import Footer, OptionList, RichLog
from textual.widgets.option_list import Option

from aoc import puzzle, store
from aoc.client import ClientError, TokenExpired
from aoc.config import LOG_LEVELS, days_in_year, is_unlocked, settings, years
from aoc.runner import Run
from aoc.submit import Countdown, Submission
from aoc.tui import art
from aoc.tui.art import GOLD, GREEN, RED
from aoc.tui.screens import (ConfirmScreen, ExampleScreen, HelpScreen, HistoryScreen, PuzzleScreen,
                             SplashScreen, TokenScreen)
from aoc.tui.widgets import (Banner, CountdownPanel, DayDetail, LivePanel, SnowField, YearBar,
                             day_prompt, event_lines, submit_event_lines)

LIGHTS_TICK = 0.5  # seconds between two frames of the header lights
LIVE_TICK = 0.1  # seconds between two redraws of the live panel
COUNTDOWN_TICK = 0.25  # seconds between two redraws of the countdown
BURST_TICK = 0.15  # seconds between two frames of the star burst
SNOW_TICK = 0.3  # seconds between two frames of the snowfall
LOG_MAX_LINES = 5000
MAIN_ACTIONS = {"cursor_down", "cursor_up", "year", "run", "submit", "cancel", "download",
                "refresh", "example", "puzzle", "history", "log_level", "token", "snow",
                "help", "quit"}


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
        Binding("s", "submit", "Submit"),
        Binding("c", "cancel", "Cancel"),
        Binding("escape", "cancel", "Cancel", show=False),
        Binding("d", "download", "Download"),
        Binding("f", "refresh", "Refresh"),
        Binding("e", "example", "Example"),
        Binding("p", "puzzle", "Puzzle"),
        Binding("h", "history", "History"),
        Binding("l", "log_level", "Log level"),
        Binding("T", "token", "Token", key_display="T"),
        Binding("n", "snow", "Snow"),
        Binding("question_mark", "help", "Help", key_display="?"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self):
        super().__init__()
        self.years = years()
        self.year = self.years[-1]
        self.day = max(d for d in range(1, days_in_year(self.year) + 1) if is_unlocked(self.year, d))
        self.log_level = settings.log_level
        self.pending: list | None = None
        # One job at a time: a run, a submission, a countdown or a network request
        self.active_run: Run | None = None
        self.submission: Submission | None = None
        self.countdown: tuple[Countdown, int, int] | None = None  # countdown, year, day
        self.countdown_timer: Timer | None = None
        self.network = False
        # (year, day, part, answer) confirmed by the user: a resubmit after a countdown
        # with the same answer doesn't ask again
        self.confirmed: tuple | None = None
        self.snow_timer: Timer | None = None

    def compose(self) -> ComposeResult:
        yield YearBar(self.years, self.year, id="years")
        with Horizontal(id="main"):
            days = OptionList(id="days")
            days.border_title = "Days"
            yield days
            with Vertical(id="right"):
                yield Banner(id="banner")
                yield DayDetail(id="detail")
                yield LivePanel(id="live")
                yield CountdownPanel(id="countdown")
                yield SnowField(id="snow")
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
        self._stop_jobs()

    def check_action(self, action: str, parameters: tuple) -> bool | None:
        """Main-screen keys do nothing while another screen (splash, puzzle, modals) is on top."""
        if action in MAIN_ACTIONS:
            return self.screen is self.screen_stack[0]
        return True

    def _busy(self) -> bool:
        """True (with a message in the log) if a job is already going on."""
        if self.active_run or self.submission:
            message = "a solution is already running (c to cancel)"
        elif self.countdown:
            message = "a submit countdown is running (c to cancel)"
        elif self.network:
            message = "waiting for the website..."
        else:
            return False
        self.write_log(message, style=GOLD)
        return True

    def _has_solution(self) -> bool:
        """True if the selected day has a solution.py, else a message in the log."""
        if store.day_status(self.year, self.day).state == "ready":
            return True
        self.write_log(f"{self.year} day {self.day}: no solution.py (d to set it up)", style=GOLD)
        return False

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

    def _refresh_day(self, year: int, day: int, burst: Text | None = None) -> None:
        """Redraw a day after something changed on disk, if it's on screen."""
        if year != self.year:
            return
        days = self.query_one("#days", OptionList)
        days.replace_option_prompt_at_index(day - 1, day_prompt(day, store.day_status(year, day), burst))
        if day == self.day:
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
        if self._busy() or not self._has_solution():
            return
        self.active_run = Run(self.year, self.day, test=test, log_level=self.log_level)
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
                self.call_from_thread(self._run_finished, run)
            except RuntimeError:
                pass

    def _on_run_event(self, event: dict) -> None:
        lines, self.pending = event_lines(event, self.pending)
        for line in lines:
            self.write_log(line)
        live = self.query_one(LivePanel)
        kind = event["event"]
        if kind == "run_start":
            self.pending = None
            live.start_run()
            live.display = True
        elif kind == "start":
            live.start_child(event["source"])
        elif kind == "phase_start":
            live.phase_start(event["phase"])
        elif kind == "phase_end":
            live.phase_end(event["phase"], event["duration"])
        elif kind == "sample":
            live.sample(event["cpu"], event["rss_mb"])

    def _run_finished(self, run: Run) -> None:
        self.active_run = None
        self.query_one(LivePanel).display = False
        self._refresh_day(run.year, run.day)

    def _tick_live(self) -> None:
        if self.active_run or self.submission:
            self.query_one(LivePanel).advance(settings.animations)

    def action_cancel(self) -> None:
        if self.active_run and not self.active_run.cancelled:
            self.write_log("cancelling...", style=GOLD)
            self.active_run.cancel()
        elif self.submission and not self.submission.cancelled:
            self.write_log("cancelling...", style=GOLD)
            self.submission.cancel()
        elif self.countdown:
            self._stop_countdown()
            self.write_log("countdown cancelled: nothing submitted", style=GOLD)

    def _stop_jobs(self) -> None:
        if self.active_run:
            self.active_run.cancel()
        if self.submission:
            self.submission.cancel()  # also releases a worker waiting on the confirm modal

    def action_quit(self) -> None:
        self._stop_jobs()
        self.exit()

    # --- Website: credentials, token, confirm ---

    def _credentials_ok(self, retry) -> bool:
        """Check .env before a request; a missing token opens the token modal, then `retry`."""
        if not settings.user_agent:
            self.write_log("AOC_USER_AGENT not set: add it to .env (see .env.example) and restart",
                           style=RED)
            return False
        if not settings.session:
            self._ask_token("AOC_SESSION is not set.", retry)
            return False
        return True

    def _ask_token(self, reason: str, retry=None) -> None:
        def saved(ok: bool | None) -> None:
            if ok:
                self.write_log("session token saved to .env", style=GREEN)
                if retry:
                    retry()
        self.push_screen(TokenScreen(reason), callback=saved)

    def _token_expired(self, retry, retried: bool) -> None:
        self.write_log("session cookie expired or invalid", style=RED)
        if retried:
            self.write_log("still not logged in: check the token (T) and try again", style=RED)
            return
        self._ask_token("The website says you are not logged in: paste a new token.", retry)

    def action_token(self) -> None:
        self._ask_token("")

    # --- Website: download, refresh ---

    def action_download(self) -> None:
        self._network_action("download", self.year, self.day, False)

    def action_refresh(self) -> None:
        self._network_action("refresh", self.year, self.day, False)

    def _network_action(self, kind: str, year: int, day: int, retried: bool) -> None:
        if self._busy():
            return
        if not is_unlocked(year, day):
            self.write_log(f"{year} day {day} is still locked", style=GOLD)
            return
        retry = lambda: self._network_action(kind, year, day, True)
        if not self._credentials_ok(retry):
            return
        page = f"GET /{year}/day/{day}"
        if kind == "download":
            if store.input_file(year, day).exists():
                input_line = "input.txt already present: not requested"
            else:
                input_line = f"GET /{year}/day/{day}/input   -> input.txt"
            message = f"{page}   -> puzzle.md, solution.py if missing\n{input_line}"
        else:
            message = f"{page}   -> puzzle.md and accepted answers"

        def confirmed(yes: bool | None) -> None:
            if yes:
                self.network = True
                self._network_worker(kind, year, day, retry, retried)
        self.push_screen(ConfirmScreen(f"{kind} {year} day {day}", message), callback=confirmed)

    @work(thread=True, group="network")
    def _network_worker(self, kind: str, year: int, day: int, retry, retried: bool) -> None:
        action = puzzle.download_day if kind == "download" else puzzle.refresh_day
        expired = False
        try:
            self.call_from_thread(self.write_log, f"{kind} {year} day {day}...", GREEN)
            for line in action(year, day):
                self.call_from_thread(self.write_log, f"  {line}")
        except TokenExpired:
            expired = True
        except ClientError as e:
            self.call_from_thread(self.write_log, f"[ERROR] {e}", RED)
        except RuntimeError:  # the app is closing
            return
        try:
            self.call_from_thread(self._network_finished, year, day, expired, retry, retried)
        except RuntimeError:
            pass

    def _network_finished(self, year: int, day: int, expired: bool, retry, retried: bool) -> None:
        self.network = False
        self._refresh_day(year, day)
        if expired:
            self._token_expired(retry, retried)

    # --- Website: submit ---

    def action_submit(self, retried: bool = False) -> None:
        if self._busy() or not self._has_solution():
            return
        year, day = self.year, self.day
        if not self._credentials_ok(lambda: self.action_submit(retried)):
            return
        self.confirmed = None
        self._start_submission(year, day, None, retried)

    def _start_submission(self, year: int, day: int, previous_hash: str | None, retried: bool) -> None:
        submission = Submission(year, day, log_level=self.log_level, previous_hash=previous_hash)
        submission.confirm = lambda part, answer: self._confirm_from_thread(submission, part, answer)
        self.submission = submission
        self._submit_worker(submission, retried)

    def _confirm_from_thread(self, submission: Submission, part: int, answer: str) -> bool:
        """Called by the worker before the POST: shows the confirm modal and waits for it."""
        key = (submission.year, submission.day, part, answer)
        if key == self.confirmed:
            self.call_from_thread(self.write_log, "same answer as before the countdown: submitting", "dim")
            return True
        url = f"/{submission.year}/day/{submission.day}"
        message = f"POST {url}/answer   part {part} = {answer}"
        if part == 1:
            message += f"\nthen GET {url} if accepted   -> puzzle.md with part 2"
        done = threading.Event()
        reply = []

        def answered(yes: bool | None) -> None:
            reply.append(bool(yes))
            done.set()
        self.call_from_thread(self.push_screen, ConfirmScreen("submit answer", message), answered)
        # Poll, so quitting the app (which cancels the submission) never leaves this thread hanging
        while not done.wait(0.2):
            if submission.cancelled:
                return False
        if reply[0]:
            self.confirmed = key
        return reply[0]

    @work(thread=True, group="run")
    def _submit_worker(self, submission: Submission, retried: bool) -> None:
        events = submission.events()
        result, expired = None, False
        try:
            for event in events:
                if event["event"] == "submit_end":
                    result = event
                self.call_from_thread(self._on_submit_event, event)
        except TokenExpired:
            expired = True
        except ClientError as e:
            self.call_from_thread(self.write_log, f"[ERROR] {e}", RED)
        except OSError as e:
            self.call_from_thread(self.write_log, f"[ERROR] {e}", RED)
        except RuntimeError:  # the app is closing: stop reading
            pass
        finally:
            events.close()
            try:
                self.call_from_thread(self._submit_finished, submission, result, expired, retried)
            except RuntimeError:
                pass

    def _on_submit_event(self, event: dict) -> None:
        self._on_run_event(event)
        for line in submit_event_lines(event):
            self.write_log(line)

    def _submit_finished(self, submission: Submission, result: dict | None, expired: bool,
                         retried: bool) -> None:
        self.submission = None
        self.query_one(LivePanel).display = False
        year, day = submission.year, submission.day
        self._refresh_day(year, day)
        if expired:
            def retry() -> None:
                self.confirmed = None  # the retry is a new request: confirm it again
                self._start_submission(year, day, submission.previous_hash, True)
            self._token_expired(retry, retried)
        elif result and result["countdown"]:
            self._start_countdown(result["countdown"], year, day)
        elif result and result["result"] == "correct":
            self._star_burst(year, day, result["part"])

    # --- Countdown ---

    def _start_countdown(self, countdown: Countdown, year: int, day: int) -> None:
        self.countdown = (countdown, year, day)
        self.query_one(CountdownPanel).display = True
        self.countdown_timer = self.set_interval(COUNTDOWN_TICK, self._tick_countdown)
        self._tick_countdown()

    def _tick_countdown(self) -> None:
        countdown, year, day = self.countdown
        if countdown.remaining() > 0:
            self.query_one(CountdownPanel).show(countdown, year, day, settings.animations)
            return
        self._stop_countdown()
        self.write_log("cooldown over: running again before submitting", style=GREEN)
        self._start_submission(year, day, countdown.hash, False)

    def _stop_countdown(self) -> None:
        if self.countdown_timer:
            self.countdown_timer.stop()
        self.countdown_timer = None
        self.countdown = None
        self.query_one(CountdownPanel).display = False

    # --- Star burst ---

    def _star_burst(self, year: int, day: int, part: int) -> None:
        self.write_log(art.star_banner_frame(art.BURST_FRAMES, part))
        if not settings.animations:
            return  # the day list already shows the new star
        banner = self.query_one(Banner)
        banner.display = True
        tick = 0

        def advance() -> None:
            nonlocal tick
            if tick >= art.BURST_FRAMES:
                timer.stop()
                banner.display = False
                self._refresh_day(year, day)
                return
            banner.update(art.star_banner_frame(tick, part))
            if year == self.year:
                days = self.query_one("#days", OptionList)
                prompt = day_prompt(day, store.day_status(year, day), art.star_burst_frame(tick))
                days.replace_option_prompt_at_index(day - 1, prompt)
            tick += 1
        timer = self.set_interval(BURST_TICK, advance)
        advance()

    # --- Screens ---

    def action_puzzle(self) -> None:
        path = store.puzzle_file(self.year, self.day)
        if not path.exists():
            self.write_log(f"{self.year} day {self.day}: no puzzle.md yet", style=GOLD)
            return
        title = f"{self.year} day {self.day}"
        self.push_screen(PuzzleScreen(title, path.read_text(encoding="utf-8")))

    def action_example(self) -> None:
        if not self._has_solution():
            return
        year, day = self.year, self.day
        self.push_screen(ExampleScreen(year, day), callback=lambda saved: self._refresh_day(year, day))

    def action_history(self) -> None:
        if self._has_solution():
            self.push_screen(HistoryScreen(self.year, self.day))

    def action_snow(self) -> None:
        snow = self.query_one(SnowField)
        snow.display = not snow.display
        if snow.display and settings.animations:
            self.snow_timer = self.set_interval(SNOW_TICK, snow.advance)
        elif self.snow_timer:
            self.snow_timer.stop()
            self.snow_timer = None

    def action_help(self) -> None:
        self.push_screen(HelpScreen())
