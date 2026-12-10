"""The Textual front-end."""


def run() -> int:
    """Start the TUI; returns the process exit code."""
    from aoc.tui.app import AocApp

    AocApp().run()
    return 0
