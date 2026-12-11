"""Local credentials, user cache and atomic files shared by both transports."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from dotenv import dotenv_values
from platformdirs import user_cache_path


def api_key():
    key = os.environ.get("OPENAI_API_KEY")
    if key is None:
        key = dotenv_values(Path.cwd() / ".env", interpolate=False).get(
            "OPENAI_API_KEY"
        )
    if not key or not all("!" <= char <= "~" for char in key):
        raise RuntimeError(
            "请设置 OPENAI_API_KEY 环境变量，或在当前目录的 .env 中配置密钥"
        )
    return key


def cache_dir(explicit=None):
    target = (
        explicit
        or os.environ.get("PREBUTTAL_CACHE")
        or os.environ.get("PUBLICATION_REVIEW_CACHE")
        or user_cache_path("prebuttal", appauthor=False)
    )
    return Path(target).expanduser()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write_bytes(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(raw)
            handle.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def dump(path, data):
    write_bytes(
        path,
        (
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        ).encode(),
    )
