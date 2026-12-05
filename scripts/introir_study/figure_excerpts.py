"""Export the three original figure or table excerpts used in the offline case cards."""
import hashlib
import json
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / 'reports/introir_vs_llm'
# Physical PDF page, then crop edges in the source page's own coordinates.
EXCERPTS = {
    'A02-2025': (11, (72, 221, 538, 355)),
    'A05-2023': (8, (50, 85, 562, 327)),
    'B10-2025': (7, (69, 249.5, 539, 432)),
}

def main():
    roster = json.loads((REPORT / 'cohort.json').read_text())['roster']
    fingerprints = {paper['id']: paper['pdf_sha256'] for paper in roster}
    dest = REPORT / 'figures'
    dest.mkdir(exist_ok=True)
    for key, (page, clip) in EXCERPTS.items():
        pdf = ROOT / 'local/seed120/pdfs' / (key + '.pdf')
        if hashlib.sha256(pdf.read_bytes()).hexdigest() != fingerprints[key]:
            raise ValueError(f'Original manuscript version differs for {key}')
        with pymupdf.open(pdf) as document:
            image = document[page-1].get_pixmap(matrix=pymupdf.Matrix(3, 3), clip=pymupdf.Rect(clip), alpha=False)
            image.save(str(dest / (key + '.png')))

if __name__ == '__main__':
    main()
