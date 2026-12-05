"""Rate-limit the existing client transport without changing any request or inference setting."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from datetime import datetime

SLOTS = 4
SPACING = 3.0
RETRY = re.compile(r'retrying sampling request \(\d+/\d+ in ([\d.]+)s\)')
TIMESTAMP = re.compile(r'(\d{4}-\d\d-\d\dT[\d:.]+Z)')
ESC = re.compile(r'\x1b\[[0-9;]*m')

@contextlib.contextmanager
def schedule(root):
    with (root / 'schedule.lock').open('a+') as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        path = root / 'schedule.json'
        state = json.loads(path.read_text()) if path.exists() else {}
        yield state
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(state))
        os.replace(tmp, path)

def backoff(root, line, seed=False):
    if '429' not in line:
        return
    line = ESC.sub('', line)
    wait = RETRY.search(line)
    stamp = TIMESTAMP.search(line)
    if not (wait and stamp):
        return
    utc = stamp[1]
    until = datetime.fromisoformat(utc.replace('Z', '+00:00')).timestamp() + float(wait[1]) + 2.
    with schedule(root) as state:
        if until > state.get('not_before', 0):
            state['not_before'] = until
        if not seed:
            with (root / 'rate_events.jsonl').open('a') as log:
                print(json.dumps({'utc': utc, 'retry_seconds': float(wait[1])}), file=log)

def slot(root):
    while True:
        wait = .5
        with schedule(root) as state:
            now = time.time()
            wait_until = max(state.get('next_start', 0), state.get('not_before', 0))
            if wait_until <= now:
                for i in range(SLOTS):
                    f = (root / f'slot-{i}.lock').open('a+')
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        f.close()
                        continue
                    state['next_start'] = now + SPACING
                    return f
            else:
                wait = min(15., wait_until - now)
        time.sleep(wait)

class PacedProcess:
    def __init__(self, root, *args, **kwargs):
        self.lease = slot(root)
        try:
            self.native = subprocess.Popen(*args, **kwargs)
        except BaseException:
            self.lease.close()
            raise
        pipe = self.native.stderr
        self.native.stderr = None
        self.errors = bytearray()
        def listen():
            with pipe:
                for line in pipe:
                    self.errors.extend(line)
                    backoff(root, line.decode(errors='replace'))
        self.reader = threading.Thread(target=listen, daemon=True)
        self.reader.start()

    def __getattr__(self, key):
        return getattr(self.native, key)

    def communicate(self, input=None, timeout=None):
        # Native retry intervals may exceed the historical 420 s wall-clock timeout.
        # High reasoning effort, completion budgets, sessions and model flags stay identical.
        stdout, _ = self.native.communicate(input=input, timeout=1800 if timeout == 420 else timeout)
        self.reader.join()
        self.lease.close()
        return stdout, bytes(self.errors)

class Transport:
    def __init__(self, root):
        self.root = root

    def Popen(self, *args, **kwargs):
        return PacedProcess(self.root, *args, **kwargs)

    def __getattr__(self, key):
        return getattr(subprocess, key)

def install(client, local):
    root = local / 'pacing'
    root.mkdir(exist_ok=True)
    for f in (local / 'attempts').glob('*/*.json'):
        record = json.loads(f.read_text())
        for line in record.get('diagnostic', '').splitlines():
            backoff(root, line, seed=True)
    client.subprocess = Transport(root)
