"""Rebuild the fixed paper register using only identity, version and boundary fields."""

import argparse
from collections import Counter
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GROUPS = {"校准": 30, "留出": 70, "dev": 8, "test": 16, "reserve_test": 16, "last_trial": 16}


def build(audit):
    papers = []
    for table in ("known_originals", "new_paired_papers", "last_trial"):
        for source in audit[table]:
            group = source.get("old_split") or source.get("split") or table
            paper = {
                "id": source["id"], "title": source["title"], "group": group,
                "audit_table": table, "year": source["year"],
                "source_page": source.get("paper_url") or source["source_url"],
                "pdf_url": source["pdf_url"], "pdf_sha256": source["source_sha"],
            }
            if table == "known_originals":
                paper["boundary"] = source["boundary"]
            else:
                version_field = "versions" if table == "new_paired_papers" else "answers"
                roles = source[version_field]
                if set(roles) != {"original", "edited"}:
                    raise ValueError(f"Incomplete historical pair: {source['id']}")
                paper["intro_start_page"] = source["intro_start_page"]
                paper["next_heading_page"] = source["next_heading_page"]
                paper["versions"] = ["original", "edited"]
                paper["edited_sha256"] = source.get("edited_sha256") or source["edited_sha"]
                for field in ("next_heading", "intro_text_sha256", "intro_visual_sha256", "version_note"):
                    if source.get(field):
                        paper[field] = source[field]
            papers.append(paper)
    if Counter(p["group"] for p in papers) != GROUPS:
        raise ValueError("Unexpected historical cohort sizes")
    for key in ("id", "pdf_sha256", "title"):
        if len({p[key] for p in papers}) != len(papers):
            raise ValueError(f"Duplicate {key} in register")
    return papers


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    args = parser.parse_args()
    records = build(json.loads(args.audit.read_text(encoding="utf-8")))
    path = ROOT / "data" / "papers.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
