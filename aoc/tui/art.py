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
