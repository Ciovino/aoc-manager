"""Advent of Code manager: the TUI with no arguments in a terminal, the CLI otherwise."""
import logging
import sys


def main() -> int:
    # Before importing aoc, so warnings about config.toml are shown
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    from aoc import cli

    if len(sys.argv) > 1 or not sys.stdout.isatty():
        return cli.main()
    from aoc import tui

    return tui.run()


if __name__ == "__main__":
    sys.exit(main())
