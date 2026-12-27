"""Runtime safeguards for the single-purpose build and evaluation commands."""

import gc
from contextlib import contextmanager
from collections.abc import Iterator


@contextmanager
def suspended_cyclic_gc() -> Iterator[None]:
    """Avoid repeatedly scanning a large, cycle-free index during a batch run."""
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        # Reference counting stays active throughout; only cycle scans are paused.
        if was_enabled:
            gc.enable()
        else:
            gc.disable()
