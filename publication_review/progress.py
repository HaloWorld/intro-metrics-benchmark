"""Review stage notifications and their terminal display."""

import os
import threading
import time
from contextlib import contextmanager
from itertools import cycle


def _ignore(_message):
    pass


class Progress:
    """Plain callbacks receive stage names and notes. The terminal also records outcomes."""

    def __init__(self, start=None, *, finish=None, note=None):
        self.start = start if start is not None else _ignore
        self.finish = finish if finish is not None else _ignore
        self.note = note if note is not None else self.start


@contextmanager
def cli_progress(stream, quiet=False):
    if quiet:
        yield Progress()
        return
    if not stream.isatty() or os.environ.get("TERM") == "dumb":
        yield Progress(lambda message: print(message, file=stream, flush=True))
        return

    outcomes = {
        "done": ("32", "✓ 完成"),
        "withheld": ("33", "! 缺测"),
        "failed": ("31", "× 失败"),
        "interrupted": ("33", "! 中断"),
    }
    use_color = not os.environ.get("NO_COLOR")
    frames = cycle("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏")
    stop = threading.Event()
    lock = threading.Lock()
    stage = ""
    started = 0.0

    def line(code, label, *, end):
        status = f"\033[{code}m{label}\033[0m" if use_color else label
        elapsed = time.monotonic() - started
        print(f"\r\033[2K{status}  {stage}  {elapsed:.1f} 秒", end=end, file=stream, flush=True)

    def settle(outcome):
        nonlocal stage
        if stage:
            line(*outcomes[outcome], end="\n")
            stage = ""

    def start(message):
        nonlocal stage, started
        with lock:
            settle("done")
            stage, started = message, time.monotonic()
            line("36", next(frames) + " 进行中", end="")

    def finish(outcome):
        with lock:
            settle(outcome)

    def note(message):
        with lock:
            settle("done")
            print(f"  · {message}", file=stream, flush=True)

    def animate():
        while not stop.wait(0.12):
            with lock:
                if stage:
                    line("36", next(frames) + " 进行中", end="")

    spinner = threading.Thread(target=animate, daemon=True)
    spinner.start()
    try:
        yield Progress(start, finish=finish, note=note)
    except KeyboardInterrupt:
        finish("interrupted")
        raise
    except BaseException:
        finish("failed")
        raise
    else:
        finish("done")
    finally:
        stop.set()
        spinner.join()
