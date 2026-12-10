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

    def __init__(self, start=None, *, finish=None, note=None, branch=None):
        self.start = start if start is not None else _ignore
        self.finish = finish if finish is not None else _ignore
        self.note = note if note is not None else self.start
        self._branch = branch

    def branch(self):
        """Give concurrent work its own live stage in a terminal."""
        return self._branch() if self._branch else self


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
    active = {}

    def line(code, label, stage):
        message, started = stage
        status = f"\033[{code}m{label}\033[0m" if use_color else label
        elapsed = time.monotonic() - started
        return f"{status}  {message}  {elapsed:.1f} 秒"

    def clear():
        if active:
            # Only the live rows below the completed history are redrawn.
            stream.write("\r\033[2K" + "\033[1A\r\033[2K" * (len(active) - 1))

    def draw():
        label = next(frames) + " 进行中"
        stream.write("\n".join(line("36", label, stage) for stage in active.values()))
        stream.flush()

    def settle(key, outcome):
        stage = active.pop(key, None)
        if stage is not None:
            print(line(*outcomes[outcome], stage), file=stream)

    def branch():
        key = object()

        def start(message):
            with lock:
                clear()
                settle(key, "done")
                active[key] = (message, time.monotonic())
                draw()

        def finish(outcome):
            with lock:
                if key in active:
                    clear()
                    settle(key, outcome)
                    draw()

        def note(message):
            with lock:
                clear()
                settle(key, "done")
                print(f"  · {message}", file=stream)
                draw()

        return Progress(start, finish=finish, note=note, branch=branch)

    def animate():
        while not stop.wait(0.12):
            with lock:
                if active:
                    clear()
                    draw()

    spinner = threading.Thread(target=animate, daemon=True)
    spinner.start()
    outcome = "done"
    try:
        yield branch()
    except KeyboardInterrupt:
        outcome = "interrupted"
        raise
    except BaseException:
        outcome = "failed"
        raise
    finally:
        stop.set()
        spinner.join()
        with lock:
            clear()
            for key in list(active):
                settle(key, outcome)
            stream.flush()
