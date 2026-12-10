"""Puzzle page HTML -> Markdown, and the download/refresh actions built on it."""
import logging
import re
from dataclasses import dataclass

from bs4 import BeautifulSoup, NavigableString, Tag

from aoc import client, store
from aoc.config import parts

log = logging.getLogger(__name__)


# --- HTML -> Markdown (ported from the old aoc-manager.py) ---

def process_inline_elements(tag: Tag) -> str:
    """Inline formatting (bold, code, links, easter eggs) of a tag as Markdown."""
    text_parts = []

    for child in tag.children:
        if isinstance(child, NavigableString):
            text_parts.append(str(child))
        elif isinstance(child, Tag):
            # Recursion for inner tag
            inner_text = process_inline_elements(child)

            if child.name == "code":
                text_parts.append(f"`{inner_text}`")
            elif child.name == "em":
                text_parts.append(f"**{inner_text}**")
            elif child.name == "a":
                href = child.get("href", "")
                text_parts.append(f"[{inner_text}]({href})")
            elif child.name == "span" and child.get("title"):
                # Hover text easter egg
                joke = child["title"]
                text_parts.append(f"{inner_text} (easter egg: {joke})")
                log.info(f"Found Easter Egg: '{inner_text} (easter egg: {joke})'")
            else:
                text_parts.append(inner_text)

    return "".join(text_parts)


def to_markdown(article_content: list) -> str:
    """Markdown for the children of an <article>, following a custom format."""
    blocks = []

    for child in article_content:
        if isinstance(child, NavigableString):
            continue  # Ignore whitespace

        if child.name == "h2":
            text = child.get_text().replace("---", "").strip()
            if "Day" in text:
                # The "Day N: Title" heading is written separately
                continue
            blocks.append(("h2", f"## {text}"))

        elif child.name == "p":
            text = process_inline_elements(child)
            blocks.append(("p", text))

        elif child.name == "pre":
            # Code blocks
            code_tag = child.find("code")
            if code_tag:
                text = code_tag.get_text()
            else:
                text = child.get_text()
            blocks.append(("code", f"```\n{text}\n```"))

        elif child.name == "ul":
            list_items = []
            for li in child.find_all("li"):
                li_text = process_inline_elements(li)
                list_items.append(f"* {li_text}")
            blocks.append(("ul", "\n".join(list_items)))

    # Custom format
    md_output = ""
    for i, (type_, content) in enumerate(blocks):
        md_output += content

        if i < len(blocks) - 1:
            next_type = blocks[i + 1][0]

            if type_ == "p" and next_type == "ul":
                # Only 1 newline if the next block is a list
                md_output += "\n"
            else:
                md_output += "\n\n"
    return md_output


@dataclass
class Puzzle:
    title: str
    markdown: str
    answers: list[str]  # accepted answers shown on the page, part 1 first


def parse_puzzle(html: str, day: int) -> Puzzle:
    """Title, Markdown description and accepted answers of a puzzle page."""
    soup = BeautifulSoup(html, "html.parser")

    h2 = soup.find("h2")
    match = re.search(r"--- Day \d+: (.+) ---", h2.text) if h2 else None
    title = match.group(1) if match else "Unknown Problem"

    articles = soup.find_all("article", class_="day-desc")
    markdown = f"# Day {day}: {title}\n"
    if len(articles) > 0:
        markdown += "## Part One\n\n"
        markdown += to_markdown(articles[0].contents.copy())
    if len(articles) > 1:
        markdown += "\n\n"
        markdown += to_markdown(articles[1].contents.copy())

    # Each solved part is followed by "Your puzzle answer was <code>...</code>."
    answers = []
    for p in soup.find_all("p"):
        code = p.find("code")
        if code and p.get_text().startswith("Your puzzle answer was"):
            answers.append(code.get_text())

    return Puzzle(title, markdown, answers)


# --- Actions ---

def download_day(year: int, day: int) -> list[str]:
    """Set up a day: puzzle.md, input.txt if missing, solution.py if missing, examples/.

    Returns a line for each thing done, for the front-end to show.
    """
    puzzle = parse_puzzle(client.fetch_puzzle(year, day), day)
    done = [f"Day {day}: {puzzle.title}"]

    created_solution = not store.solution_file(year, day).exists()
    store.create_day(year, day, puzzle.title)
    store.save_puzzle(year, day, puzzle.markdown)
    done.append(f"wrote {store.puzzle_file(year, day)}")
    if created_solution:
        done.append(f"created {store.solution_file(year, day)}")
    else:
        done.append("solution.py already present, kept")

    # The page is saved first, so a failing input request doesn"t lose it
    if store.input_file(year, day).exists():
        done.append("input.txt already present, not downloaded")
    else:
        store.save_input(year, day, client.fetch_input(year, day))
        done.append(f"downloaded {store.input_file(year, day)}")
    return done


def refresh_day(year: int, day: int) -> list[str]:
    """Rewrite puzzle.md and record accepted answers shown on the page but missing locally.

    Returns a line for each thing done, for the front-end to show.
    """
    puzzle = parse_puzzle(client.fetch_puzzle(year, day), day)
    store.save_puzzle(year, day, puzzle.markdown)
    done = [f"Day {day}: {puzzle.title}", f"wrote {store.puzzle_file(year, day)}"]

    recorded = store.load_answers(year, day)
    for part, answer in enumerate(puzzle.answers[:parts(year, day)], start=1):
        if recorded.get(f"part_{part}"):
            continue
        store.save_answer(year, day, part, answer, hash=None)
        done.append(f"recorded accepted answer for part {part}: {answer}")
    if len(done) == 2:
        done.append("no new accepted answers")
    return done
