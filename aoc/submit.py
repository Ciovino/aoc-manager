"""Submitting an answer: pick the part, fresh run, guardrails, POST, response, cooldown.

Shared by CLI and TUI. `Submission.events()` is one attempt and never sleeps for a cooldown:
when the website makes us wait, the attempt ends with a `Countdown` and the front-end waits
(printing or animating it), then starts a new `Submission` with `previous_hash`.

Besides the run's own events (see runner.py) an attempt yields: submit_start, cooldown,
warning, info, guardrail, submitting, response and a final submit_end.
"""
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

from bs4 import BeautifulSoup

from aoc import client, puzzle, store
from aoc.config import parts, settings
from aoc.runner import Run

FALLBACK_WAIT = 60  # seconds, when the website asks to wait without saying how long
WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def _now() -> datetime:
    return datetime.now().astimezone()


# --- Response page ---

@dataclass
class Response:
    result: str  # correct, too_high, too_low, wrong, too_recent, wrong_level or unknown
    wait_seconds: int | None  # delay asked by the website, if it gives one
    message: str  # the page's text, for the user


def parse_wait(text: str) -> int | None:
    """Seconds to wait from "You have 1m 23s left to wait" or "please wait one minute"."""
    match = re.search(r"You have ((?:\d+[hms]\s*)+)left to wait", text)
    if match:
        units = {"h": 3600, "m": 60, "s": 1}
        return sum(int(n) * units[u] for n, u in re.findall(r"(\d+)([hms])", match.group(1)))
    match = re.search(r"wait (\w+) minutes?", text, re.IGNORECASE)
    if match:
        word = match.group(1).lower()
        minutes = int(word) if word.isdigit() else WORD_NUMBERS.get(word)
        if minutes:
            return minutes * 60
    return None


def parse_response(html: str) -> Response:
    """Classify the answer page (checks ported from the old aoc-manager.py)."""
    soup = BeautifulSoup(html, "html.parser")
    article = soup.find("article")
    text = " ".join((article or soup).get_text().split())

    if "That's the right answer" in text:
        return Response("correct", None, text)
    if "not the right answer" in text:
        if "too high" in text:
            result = "too_high"
        elif "too low" in text:
            result = "too_low"
        else:
            result = "wrong"
        return Response(result, parse_wait(text), text)
    if "You gave an answer too recently" in text:
        return Response("too_recent", parse_wait(text), text)
    if "You don't seem to be solving the right level" in text:
        return Response("wrong_level", None, text)
    return Response("unknown", None, text)


# --- Before submitting ---

def pick_part(year: int, day: int) -> int | None:
    """Lowest part without an accepted answer (the last day only has part 1); None if solved."""
    answers = store.load_answers(year, day)
    for part in range(1, parts(year, day) + 1):
        if not answers.get(f"part_{part}"):
            return part
    return None


def _as_int(answer: str) -> int | None:
    try:
        return int(answer.strip())
    except ValueError:
        return None


def check_guardrails(year: int, day: int, part: int, answer: str) -> str | None:
    """Why this answer must not be sent, from this part's past submissions; None if it can go."""
    submissions = [s for s in store.load_history(year, day)["submissions"] if s["part"] == part]
    for s in submissions:
        if s["answer"] == answer and s["result"] != "correct":
            return f"{answer} was already rejected for part {part} ({s['result'].replace('_', ' ')})"

    value = _as_int(answer)
    if value is None:
        return None
    too_high = [v for s in submissions if s["result"] == "too_high" and (v := _as_int(s["answer"])) is not None]
    too_low = [v for s in submissions if s["result"] == "too_low" and (v := _as_int(s["answer"])) is not None]
    if too_high and value >= min(too_high):
        return f"{answer} is not below {min(too_high)}, already too high for part {part}"
    if too_low and value <= max(too_low):
        return f"{answer} is not above {max(too_low)}, already too low for part {part}"
    return None


# --- Countdown ---

@dataclass
class Countdown:
    """A cooldown the front-end waits out before the next attempt."""
    website_until: datetime  # when the website accepts answers again (cooldown_until)
    margin: int  # extra seconds on top, to be safe
    hash: str  # solution hash when the countdown started

    def website_remaining(self) -> float:
        return max(0.0, (self.website_until - _now()).total_seconds())

    def remaining(self) -> float:
        until = self.website_until + timedelta(seconds=self.margin)
        return max(0.0, (until - _now()).total_seconds())

    def label(self) -> str:
        """e.g. "waiting 30s (website: 10s)"."""
        return f"waiting {_seconds(self.remaining())} (website: {_seconds(self.website_remaining())})"


def _seconds(seconds: float) -> str:
    minutes, secs = divmod(int(seconds + 0.999), 60)  # round up: never show 0s while waiting
    return f"{minutes}m {secs:02d}s" if minutes else f"{secs}s"


# --- One attempt ---

class Submission:
    """One submit attempt; `events()` drives it and `cancel()` may be called from another thread."""

    def __init__(self, year: int, day: int, skip_examples: bool = False,
                 log_level: str | None = None, previous_hash: str | None = None,
                 confirm: Callable[[int, str], bool] | None = None):
        self.year = year
        self.day = day
        self.skip_examples = skip_examples
        self.log_level = log_level
        self.previous_hash = previous_hash  # hash that started the countdown, if any
        self.confirm = confirm  # optional confirm(part, answer) -> bool, asked before the POST
        self.cancelled = False
        self._run: Run | None = None

    def cancel(self) -> None:
        """Stop the current run, if any; nothing is submitted afterwards."""
        self.cancelled = True
        if self._run is not None:
            self._run.cancel()

    def events(self) -> Iterator[dict]:
        """Yield every event of the attempt, ending with a single submit_end."""
        year, day = self.year, self.day
        part = pick_part(year, day)
        yield {"event": "submit_start", "year": year, "day": day, "part": part}

        def end(ok: bool, result: str, message: str | None = None, answer: str | None = None,
                countdown: Countdown | None = None) -> dict:
            return {"event": "submit_end", "ok": ok, "result": result, "part": part,
                    "answer": answer, "message": message, "countdown": countdown}

        if part is None:
            yield end(True, "solved", "already solved, nothing to submit")
            return

        cooldown = store.get_cooldown(year, day)
        if cooldown and cooldown > _now():
            yield from self._countdown(cooldown, store.solution_hash(year, day), end)
            return

        # Always a fresh run: cached answers may come from older code
        self._run = Run(year, day, part=part, test=not self.skip_examples, log_level=self.log_level)
        if self.cancelled:
            self._run.cancel()
        run_end = None
        for event in self._run.events():
            if event["event"] == "run_end":
                run_end = event
            yield event
        self._run = None

        if self.cancelled or not run_end["ok"]:
            yield end(False, "cancelled" if self.cancelled else "run_failed",
                      None if self.cancelled else "run failed: nothing submitted")
            return
        hash = run_end["hash"]
        answer = run_end["answers"][f"part_{part}"]
        if answer is None:
            yield end(False, "no_answer", f"part {part} returned None: nothing submitted")
            return
        if self.previous_hash and self.previous_hash != hash:
            yield {"event": "warning",
                   "message": f"solution.py changed during the countdown ({self.previous_hash} -> {hash})"}

        blocked = check_guardrails(year, day, part, answer)
        if blocked:
            yield {"event": "guardrail", "part": part, "answer": answer, "message": blocked}
            yield end(False, "blocked", "nothing submitted", answer)
            return

        if self.confirm and not self.confirm(part, answer):
            yield end(False, "cancelled", "not submitted", answer)
            return
        if self.cancelled:  # cancel() arrived while the confirmation was open
            yield end(False, "cancelled", None, answer)
            return

        yield {"event": "submitting", "part": part, "answer": answer}
        response = parse_response(client.post_answer(year, day, part, answer))
        yield {"event": "response", "part": part, "answer": answer, "result": response.result,
               "wait_seconds": response.wait_seconds, "message": response.message}

        if response.result == "correct":
            store.save_answer(year, day, part, answer, hash)
            store.record_submission(year, day, hash, part, answer, "correct")
            store.set_cooldown(year, day, None)
            if part == 1:
                yield from self._refresh()
            yield end(True, "correct", f"part {part} accepted", answer)
        elif response.result in ("too_high", "too_low", "wrong"):
            store.record_submission(year, day, hash, part, answer, response.result)
            wait = response.wait_seconds or FALLBACK_WAIT
            store.set_cooldown(year, day, _now() + timedelta(seconds=wait))
            yield end(False, response.result, f"wrong answer, next submit possible in {_seconds(wait)}", answer)
        elif response.result == "too_recent":
            # Not judged by the website: no submission recorded, try again after the wait
            wait = response.wait_seconds or FALLBACK_WAIT
            until = _now() + timedelta(seconds=wait)
            store.set_cooldown(year, day, until)
            yield from self._countdown(until, hash, end, answer)
        elif response.result == "wrong_level":
            yield end(False, "wrong_level",
                      "the website expects another part: refresh the day to update answers.json", answer)
        else:
            yield end(False, "unknown", f"unexpected response: {response.message}", answer)

    def _countdown(self, until: datetime, hash: str, end, answer: str | None = None) -> Iterator[dict]:
        countdown = Countdown(until, settings.cooldown_margin_seconds, hash)
        yield {"event": "cooldown", "countdown": countdown}
        yield end(False, "cooldown", countdown.label(), answer, countdown)

    def _refresh(self) -> Iterator[dict]:
        """After part 1 the page shows part 2: rewrite puzzle.md (one request)."""
        try:
            for line in puzzle.refresh_day(self.year, self.day):
                yield {"event": "info", "message": line}
        except client.ClientError as e:
            yield {"event": "warning", "message": f"puzzle.md not refreshed: {e}"}
