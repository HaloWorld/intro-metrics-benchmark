"""Deterministic, offline-friendly files for the cross-edition benchmark."""
import gzip
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'data/peer_editions'
REPORT = ROOT / 'reports/reviewer_criteria'
LOCAL = ROOT / 'local/reviewer-criteria'
OLD = ROOT / 'reports/peer_tier_benchmark'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def file_hash(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def checked(path, expected):
    if file_hash(path) != expected:
        raise ValueError(f'Unexpected source fingerprint: {path}')
    return path


def write_bytes(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(raw)
    Path(tmp.name).replace(path)


def dump(path, data):
    write_bytes(path, (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode())


def jsonl(path, rows):
    raw = ''.join(json.dumps(row, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n' for row in rows).encode()
    write_bytes(path, gzip.compress(raw, compresslevel=9, mtime=0) if path.suffix == '.gz' else raw)


def read_rows(path):
    with (gzip.open(path, 'rt', encoding='utf8') if path.suffix == '.gz' else path.open(encoding='utf8')) as src:
        return [json.loads(line) for line in src]


def order(edition, paper_id):
    return digest(('review-intro-v1|' + edition + '|' + paper_id).encode())


def blind_id(edition, paper_id):
    return digest(('anonymous-packet-v1|' + edition + '|' + paper_id).encode())[:24]
