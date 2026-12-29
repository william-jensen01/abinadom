"""Run a build step's per-talk or per-page HTML work on every core. Results come back in input order, so what is written, and the
order it is written in, is the same as in a plain loop."""
from __future__ import annotations

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from typing import Callable, Iterable, Iterator

MIN_ITEMS = 200  # below this, starting the workers costs more than it saves


@contextmanager
def ordered_map(n_items: int) -> Iterator[Callable[[Callable, Iterable], Iterable]]:
    """`with ordered_map(n) as pmap: for result in pmap(fn, items)`. fn must be a module-level function."""
    workers = os.cpu_count() or 1
    if workers == 1 or n_items < MIN_ITEMS:
        yield map
        return
    # spawn, as in scripts/run_pipeline.py: a fork of a process with threads can deadlock
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        yield lambda fn, items: pool.map(fn, items, chunksize=8)
