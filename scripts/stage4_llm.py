"""Collect the optional, frozen text-only LLM factors with an OpenAI project credential."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from getpass import getpass
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import sentence_semantics as sem, sources
from scripts.stage4_features import bundles

MODEL = "gpt-5.4-mini-2026-03-17"
ORIGIN = "https://api.openai.com/v1/"
CACHE = sources.LOCAL / "stage4-llm-cache.jsonl"


def api(key, path, body=None):
    req = Request(
        ORIGIN + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    for attempt in range(3):
        try:
            with urlopen(req, timeout=150) as response:
                return json.load(response)
        except HTTPError as exc:
            try:
                code = str(json.load(exc)["error"]["code"])
            except (KeyError, TypeError, ValueError):
                code = "unspecified"
            if (
                code in ("insufficient_quota", "credit_balance_exhausted")
                or exc.code not in (429, 500, 502, 503, 504)
                or attempt == 2
            ):
                # API error messages can contain partial credentials. Only emit the error code.
                raise RuntimeError(f"OpenAI HTTP {exc.code}, code {code}") from None
        except (TimeoutError, URLError):
            if attempt == 2:
                raise RuntimeError("OpenAI connection failed after three attempts") from None
        time.sleep(2 ** (attempt + 1))


def score(key, doc_id, packet):
    sids = [row[0] for row in packet["sentences"]]
    triple = {
        "type": "array",
        "items": {"type": "integer", "enum": [0, 1, 2, 3, 4]},
        "minItems": 3,
        "maxItems": 3,
    }
    schema = {
        "type": "object",
        "properties": {sid: triple for sid in sids},
        "required": sids,
        "additionalProperties": False,
    }
    request = dict(
        model=MODEL,
        instructions=sem.LLM_PROMPT,
        input="Manuscript JSON:\n" + json.dumps(packet, ensure_ascii=False),
        reasoning={"effort": "low"},
        text={
            "format": {
                "type": "json_schema",
                "name": "sentence_risks",
                "strict": True,
                "schema": schema,
            }
        },
        store=False,
        max_output_tokens=max(4096, 40 * len(sids) + 2048),
    )
    for attempt in range(2):
        response = api(key, "responses", request)
        text = "".join(
            block["text"]
            for item in response.get("output", [])
            if item["type"] == "message"
            for block in item["content"]
            if block["type"] == "output_text"
        )
        try:
            if response["status"] != "completed" or response["model"] != MODEL:
                raise ValueError("incomplete response or changed model")
            by_id = json.loads(text)
            if set(by_id) != set(sids):
                raise ValueError("sentence keys do not match")
            record = dict(
                doc_id=doc_id,
                model=MODEL,
                provider="openai",
                input_sha256=sem.digest([sem.LLM_PROMPT, packet]),
                scores=[[sid, *by_id[sid]] for sid in sids],
                usage=response["usage"],
            )
            sem.validate_llm(doc_id, packet, record)
            return record
        except (IndexError, KeyError, TypeError, ValueError):
            if attempt:
                raise ValueError(
                    f"{doc_id}: invalid sentence scores twice under the fixed prompt"
                ) from None


def collect(key, universe):
    # An initial real scoring request authenticates and tests this project's Responses permission.
    cache = sem.llm_cache().copy() if CACHE.exists() else {}
    unseen = []
    for _, ir, content in bundles(universe):
        doc_id = ir["doc_id"]
        packet = sem.llm_payload(ir, content)
        record = cache.get(doc_id)
        if record:
            if record["model"] != MODEL or record["provider"] != "openai":
                raise ValueError("unexpected provider or model in LLM cache")
            sem.validate_llm(doc_id, packet, record)
        else:
            unseen.append((doc_id, packet))

    def save(record):
        cache[record["doc_id"]] = record
        temp = CACHE.with_suffix(".partial")
        temp.write_text(
            "".join(json.dumps(v, separators=(",", ":")) + "\n" for v in cache.values())
        )
        temp.replace(CACHE)

    if unseen:
        if not key and sys.stdin.isatty():
            key = getpass("OpenAI project key (hidden): ")
        if not key:
            raise SystemExit("Missing scores: set OPENAI_API_KEY or use the hidden terminal prompt")
        save(score(key, *unseen[0]))
        print("First complete sentence response validated and cached.", flush=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            # Only a small batch is in flight; a quota or format error stops dispatch.
            for pos in range(1, len(unseen), 4):
                batch = unseen[pos : pos + 4]
                pending = [pool.submit(score, key, doc_id, packet) for doc_id, packet in batch]
                for task in pending:
                    save(task.result())
                print(
                    f"{universe}: {min(pos + 4, len(unseen))}/{len(unseen)} new records cached",
                    flush=True,
                )
        sem.llm_cache.cache_clear()
    print(f"{universe}: all requested LLM rows validated.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("universe", choices=["historical400", "dev"])
    args = p.parse_args()
    collect(os.getenv("OPENAI_API_KEY"), args.universe)
