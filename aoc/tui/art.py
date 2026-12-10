"""All ASCII art and animation frames of the TUI: plain strings and tick -> Text functions."""
from rich.text import Text

GREEN = "#00cc00"
GOLD = "#ffff66"
SILVER = "#9999cc"
RED = "#ff4040"
LIGHT_COLOURS = [RED, GOLD, GREEN, SILVER]

# --- Splash ---

TREE = r"""
             *
            /o\
           /...\
          /..*..\
         /.*...o.\
        /*...o...*\
       /...o...*...\
      /..o...*...o..\
     /.o...*...o...*.\
    /o...*...o...*...o\
   /...*...o...*...o...\
  /..*...o...*...o...*..\
 /.*...o...*...o...*...o.\
            |||
            |||
""".strip("\n").splitlines()

TITLE = [
    "",
    "a d v e n t   o f   c o d e",
    "          manager",
    "",
    "       press any key",
]

# The tree grows over the frames while its lights twinkle; the last frame adds the title
SPLASH_FRAMES = 40
TREE_FRAMES = SPLASH_FRAMES - 4  # a few frames of the full tree before the title


def _tree_line(line: str, tick: int) -> Text:
    text = Text()
    for i, char in enumerate(line):
        if char == "*":
            style = f"bold {GOLD}" if (i + tick) % 3 else f"dim {GOLD}"
            text.append(char, style=style)
        elif char == "o":
            text.append(char, style=f"bold {LIGHT_COLOURS[(i + tick) % len(LIGHT_COLOURS)]}")
        elif char == "|":
            text.append(char, style="#8b5a2b")
        else:
            text.append(char, style=GREEN)
    return text


def splash_frame(tick: int) -> Text:
    """The tree grown up to frame `tick`, then the title once all frames are done."""
    rows = min(len(TREE), 1 + tick * len(TREE) // TREE_FRAMES)
    # Pad with empty lines so the art doesn't jump while it grows
    lines = [_tree_line(line, tick) for line in TREE[:rows]] + [Text("")] * (len(TREE) - rows)
    if tick >= SPLASH_FRAMES:
        lines += [Text(line, style=f"bold {GREEN}") for line in TITLE]
    else:
        lines += [Text("")] * len(TITLE)
    return Text("\n").join(lines)


# --- Header lights ---

LIGHTS = "o  *  o  *  o  *  o"


def lights_frame(tick: int) -> Text:
    """A string of lights; each one changes colour and brightness with the tick."""
    text = Text()
    index = 0
    for char in LIGHTS:
        if char == " ":
            text.append(char)
            continue
        colour = LIGHT_COLOURS[(index + tick) % len(LIGHT_COLOURS)]
        style = f"bold {colour}" if (index + tick) % 3 else f"dim {colour}"
        text.append(char, style=style)
        index += 1
    return text


# --- Run spinner ---

SPINNER = [".+.", "-x-", "'*'", "-x-"]


def spinner_frame(tick: int) -> Text:
    """A tiny snowflake that turns while a solution runs."""
    return Text(SPINNER[tick % len(SPINNER)], style=f"bold {GOLD}")


# --- Star earned ---

# The stars cell of the day list: a spark that grows, flashes, then settles on the star
BURST = [" .", ".+", "+*", "*#", "##", "#*", "**", "##", "**", "##"]
BANNER = "a new star!"
BURST_FRAMES = 20  # ticks of the burst and of the banner


def star_burst_frame(tick: int) -> Text:
    """The stars cell while a new star bursts; the caller shows the real stars afterwards."""
    style = f"bold {GOLD}" if tick % 2 else GOLD
    return Text(BURST[min(tick, len(BURST) - 1)], style=style)


def star_banner_frame(tick: int, part: int) -> Text:
    """A one-line banner with sparks moving out from the message."""
    sparks = ".+*#*+."
    width = min(tick, len(sparks))
    left = sparks[:width][::-1].rjust(len(sparks))
    right = sparks[:width].ljust(len(sparks))
    text = Text(left, style=GOLD)
    text.append(f"  {BANNER} (part {part})  ", style=f"bold {GOLD}")
    text.append(right, style=GOLD)
    return text


# --- Countdown ---

DIGITS = {
    "0": [" ### ", "#   #", "#   #", "#   #", " ### "],
    "1": ["  #  ", " ##  ", "  #  ", "  #  ", " ### "],
    "2": [" ### ", "#   #", "  ## ", " #   ", "#####"],
    "3": ["#### ", "    #", " ### ", "    #", "#### "],
    "4": ["#   #", "#   #", "#####", "    #", "    #"],
    "5": ["#####", "#    ", "#### ", "    #", "#### "],
    "6": [" ### ", "#    ", "#### ", "#   #", " ### "],
    "7": ["#####", "    #", "   # ", "  #  ", "  #  "],
    "8": [" ### ", "#   #", " ### ", "#   #", " ### "],
    "9": [" ### ", "#   #", " ####", "    #", " ### "],
    ":": ["   ", " o ", "   ", " o ", "   "],
}


def countdown_digits(seconds: float) -> Text:
    """Seconds left in big ASCII digits: "M:SS", or "SS" under a minute."""
    minutes, secs = divmod(int(seconds + 0.999), 60)  # round up, like the label
    label = f"{minutes}:{secs:02d}" if minutes else f"{secs:02d}"
    colour = RED if seconds <= 5 else GOLD
    rows = ["  ".join(DIGITS[char][row] for char in label) for row in range(5)]
    return Text("\n".join(rows), style=f"bold {colour}")


# --- Snowfall ---

def snow_frame(tick: int, width: int, height: int) -> Text:
    """Falling '.' and '*' in a width x height box; positions come only from the tick."""
    grid = [[" "] * width for _ in range(height)]
    for column in range(width):
        seed = (column * 7919 + 13) % 101
        if seed % 4:  # snow in about a quarter of the columns
            continue
        period = height + 3 + seed % 7  # a pause above the box before the flake comes back
        speed = 1 + seed % 2
        for offset in (0, period // 2):
            row = (tick * speed // 2 + seed + offset) % period
            if row < height:
                grid[row][column] = "*" if (seed + offset) % 3 == 0 else "."
    text = Text()
    for i, row in enumerate(grid):
        for char in row:
            text.append(char, style="bold white" if char == "*" else "dim white")
        if i < height - 1:
            text.append("\n")
    return text
