"""Independent body-only checks and blinded visual spot-check sheets for new packets."""

from collections import Counter
from io import BytesIO
import re
from .bootstrap import environment
from .common import OUT, order, read, write, sha
from .cohorts import WORK, candidate_queue


def examine():
    environment()
    from scripts.reviewer_criteria.v3_screen.maintext_followup import ambiguous
    from scripts.reviewer_criteria.v3_screen.maintext_gate import main_blocks
    from scripts.reviewer_criteria.v3_screen.material_checks import (
        CAPTION,
        CELL_FRACTION,
        NUMBER,
        source_window,
    )
    from bs4 import BeautifulSoup
    from PIL import Image, ImageDraw, ImageOps

    q, _ = candidate_queue()
    led = read(OUT / "gate-ledger.json")
    holds = {}
    inspections = {}
    for p in q:
        k = p["blind_id"]
        if not led[k]["pass"] or p["gate"] == "cleared":
            continue
        packet = read(OUT / "packets" / (k + ".json"))
        main = main_blocks(packet["blocks"])
        issues = []
        tables = []
        tex = (
            (WORK / p["source"]["tex"]["cache_path"]).read_text()
            if p["carrier"] == "initial_md_tex"
            else ""
        )
        for i, b in enumerate(main):
            if "<table" not in b["text"].lower():
                continue
            for tb in BeautifulSoup(b["text"], "html.parser").find_all("table"):
                cs = [" ".join(v.stripped_strings) for v in tb.find_all(["th", "td"])]
                nums = set(NUMBER.findall(" ".join(cs)))
                neighbors = [v["text"] for v in main[max(0, i - 3) : i + 4] if v != b]
                caps = [m[1] for n in neighbors if (m := CAPTION.match(n))]
                found, anchor = source_window([tex], caps, nums, neighbors)
                bad = ambiguous(tb)
                tables.append(
                    {
                        "block": b["id"],
                        "numbers": len(nums),
                        "companion_numbers": len(found),
                        "anchor": anchor,
                        "repeated_headers": len(bad),
                    }
                )
                if bad:
                    issues.append([b["id"], "ambiguous_numeric_column_headers"])
                if any(CELL_FRACTION.match(x) for x in cs):
                    issues.append([b["id"], "ambiguous_fraction"])
                if tex and len(nums) >= 6 and len(nums - found) >= 3:
                    issues.append([b["id"], "unconfirmed_companion_table_values"])
        if issues:
            holds[k] = issues
        inspections[k] = {
            "tables": tables,
            "core_blocks": len(main),
            "visuals": sum(len(b["figures"]) for b in main),
        }
    samples = sorted(
        (p for p in q if p["blind_id"] in inspections and p["blind_id"] not in holds),
        key=lambda p: order(p["blind_id"], "independent-material-spot"),
    )
    sampled = samples[:22] + [p for p in samples[22:] if p["carrier"] == "native_pdf"]
    audit = []
    for i, p in enumerate(sampled):
        k = p["blind_id"]
        bs = main_blocks(read(OUT / "packets" / (k + ".json"))["blocks"])
        choose = []
        for criterion in (
            lambda b: b["kind"] == "heading" and len(b["text"]) > 5,
            lambda b: b["figures"],
            lambda b: "<table" in b["text"]
            or re.search(r"(?:theorem|proposition|corollary)", b["text"], re.I),
            lambda b: "\\frac" in b["text"]
            or re.search(r"\b(?:proof|estimate|accuracy|experiment)\b", b["text"], re.I),
        ):
            hit = next((b for b in bs[2:] if criterion(b) and b not in choose), None)
            if hit:
                choose.append(hit)
        snippets = [
            {"block": v["id"], "text": v["text"][:350], "visuals": [f["sha256"] for f in v["figures"]]}
            for v in choose
        ]
        audit.append({"inspection": i + 1, "blind_id": k, "sources": snippets, "main_blocks": len(bs)})
        page = Image.new("RGB", (600, 460), "white")
        d = ImageDraw.Draw(page)
        d.text((8, 3), f"{i+1:02d}   " + ", ".join(b["id"] for b in choose), fill="black")
        fig = next((f for v in choose for f in v["figures"]), None)
        if fig:
            with Image.open(OUT / fig["file"]) as im:
                im = im.convert("RGB")
                im.thumbnail((580, 345))
                page.paste(im, (10, 25))
        line = " ".join(choose[-1]["text"].split()) if choose else ""
        for j in range(3):
            d.text(
                (10, 378 + j * 19),
                line[j * 88 : (j + 1) * 88].encode("ascii", "replace").decode(),
                fill="black",
            )
        if i % 4 == 0:
            sheet = Image.new("RGB", (1200, 920), "white")
        sheet.paste(page, ((i % 2) * 600, ((i % 4) // 2) * 460))
        if i % 4 == 3 or i == len(sampled) - 1:
            mem = BytesIO()
            sheet.save(mem, "JPEG", quality=86)
            write(OUT / "audit/material" / f"sheet-{i//4+1}.jpg", mem.getvalue(), raw=True)
    write(OUT / "independent-material-holds.json", holds)
    write(OUT / "audit/material-checks.json", inspections)
    write(OUT / "audit/material-spot.json", audit)
    print("new checks", len(inspections), "holds", len(holds), "spot", len(audit))


if __name__ == "__main__":
    examine()
