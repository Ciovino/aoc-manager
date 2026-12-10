"""Helpers available in every solution through `from utils import *`."""
import logging
import re
from collections import defaultdict, Counter, deque
from functools import cache
from itertools import combinations, permutations, product
from math import gcd, lcm, ceil, floor, prod

# Grid neighbours as (row, col) offsets: up, right, down, left
DIRECTIONS = [(-1, 0), (0, 1), (1, 0), (0, -1)]


def log(*args):
    """Like print, but only shown when the log level is DEBUG."""
    if logging.getLogger().isEnabledFor(logging.DEBUG):
        logging.debug(" ".join(str(a) for a in args))


def find_numbers(text):
    """All integers in a string, including negatives."""
    return [int(n) for n in re.findall(r"-?\d+", text)]
