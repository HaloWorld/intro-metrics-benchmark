"""Fetch one paper's original PDF and verify it against the text manifest."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "benchmark"

def fetch(paper_id, directory):
    rows = (json.loads(line) for split in ("dev", "test")
            for line in (DATA / (split + ".jsonl")).read_text(encoding="utf-8").splitlines())
    item = next((r for r in rows if r["id"] == paper_id), None)
    if item is None:
        raise ValueError("unknown paper ID")
    source = item["source"]
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / (paper_id + ".pdf")
    if output.is_file():
        if hashlib.sha256(output.read_bytes()).hexdigest() == source["sha256"]:
            return output, item["intro_pages"]
        raise ValueError(f"the existing file differs from the manifest: {output}")
    errors = []
    for url in dict.fromkeys(u for u in (source.get("version_url"), source["url"], source["resolved_url"]) if u):
        tmp = None
        try:
            req = Request(url, headers={"User-Agent": "ConferenceIntroResearch/1.0"})
            with urlopen(req, timeout=45) as response, NamedTemporaryFile(dir=directory, delete=False) as dest:
                tmp = Path(dest.name)
                digest = hashlib.sha256()
                while block := response.read(256 * 1024):
                    dest.write(block)
                    digest.update(block)
            if digest.hexdigest() != source["sha256"]:
                raise ValueError("the source returned a different version or an HTML page")
            tmp.replace(output)
            return output, item["intro_pages"]
        except (OSError, ValueError, URLError) as exc:
            errors.append(str(exc))
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
    raise ValueError("unable to recover the recorded PDF: " + " / ".join(errors))

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("paper_id")
    cli.add_argument("--directory", type=Path, default=ROOT / "local" / "benchmark-pdfs")
    args = cli.parse_args()
    try:
        path, pages = fetch(args.paper_id, args.directory)
    except (OSError, ValueError) as err:
        cli.exit(1, f"{err}\n")
    print(f"{path}\nIntroduction on original PDF pages {', '.join(map(str, pages))}")
