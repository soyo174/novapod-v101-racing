"""Shared process lock used by this experiment. Function copied from the original local arena."""
from contextlib import contextmanager
import os


@contextmanager
def exclusive(path):
    """The OS releases this lock on process exit, including abnormal exits."""
    with path.open("a+b") as f:
        f.seek(0, os.SEEK_END)
        if not f.tell():
            f.write(b"0")
            f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError(f"Another arena process is using {path.parent}") from exc
        yield
