"""Resolve one manuscript without giving its filename, URL or PDF metadata to the reader."""

import io
import json
import re
from collections import Counter
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, quote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .model import sha
from .source import markdown
from .storage import digest, dump, write_bytes

LIMIT = 48 * 1024 * 1024
ARXIV = r"(?:\d{4}\.\d{4,5}|[a-z][a-z.-]+/\d{7})(?:v[1-9]\d*)?"
NOTE = r"[A-Za-z0-9_-]{1,128}"
NUMBER = r"(?:[1-9]\d?(?:\.\d{1,2})*|[IVX]{1,5})"
INTRO = (
    r"(?:introduction(?:\s+and\s+(?:overview|motivation|background))?|引言|绪论|绪論)"
)
COMMON = re.compile(
    rf"^(?:{INTRO}|abstract|background|related work|preliminaries|methods?|methodology|"
    r"experiments?(?: and results)?|evaluation|results?(?: and discussion)?|discussion|conclusions?"
    r"(?: and (?:future work|discussion|limitations))?|limitations?|references|bibliography|acknowledg(?:e)?ments?|"
    r"appendi(?:x|ces)(?:\s+[A-Z])?|supplementary material|摘要|背景|相关工作|方法|实验|结果|讨论|结论|"
    r"局限性|致[谢謝]|参考文献|參考文獻|附录)[.:：]?$",
    re.IGNORECASE,
)
NUMBERED = re.compile(rf"^({NUMBER})(?:[.)、]\s*|\s+)([^\d\W].{{0,95}})$")
JOINED = re.compile(rf"^({NUMBER})[.)]?({INTRO}|[A-Z][a-z][^\n]{{1,65}})$")


def web_url(value):
    u = urlsplit(value)
    if (
        u.scheme not in ("http", "https")
        or not u.hostname
        or u.username is not None
        or u.password is not None
    ):
        raise ValueError("论文链接需要不含账号密码的 HTTP(S) 地址")
    return u


class WebRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        web_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def document_url(value):
    arxiv = re.fullmatch(r"(?:arxiv:\s*)?(" + ARXIV + ")", value, re.IGNORECASE)
    if arxiv:
        return "https://arxiv.org/pdf/" + arxiv[1]
    note = re.fullmatch(r"openreview:\s*(" + NOTE + ")", value, re.IGNORECASE)
    if note or re.fullmatch(r"(?=[A-Za-z0-9_-]*[A-Z])[A-Za-z0-9_-]{10,11}", value):
        return "https://openreview.net/pdf?id=" + quote(note[1] if note else value)
    if not re.match(r"^https?://", value, re.IGNORECASE):
        return None
    u = web_url(value)
    host = u.hostname.lower()
    if host in ("arxiv.org", "www.arxiv.org", "export.arxiv.org"):
        path = re.fullmatch(
            r"/(?:abs|pdf|html)/(" + ARXIV + r")(?:\.pdf)?/?",
            unquote(u.path),
            re.IGNORECASE,
        )
        if path:
            return "https://arxiv.org/pdf/" + path[1]
    if host in ("openreview.net", "www.openreview.net") and u.path.rstrip("/") in (
        "/forum",
        "/pdf",
    ):
        ids = parse_qs(u.query).get("id", [])
        if len(ids) != 1 or not re.fullmatch(NOTE, ids[0]):
            raise ValueError("OpenReview 链接需要唯一的论文 id")
        return "https://openreview.net/pdf?id=" + quote(ids[0])
    return value


def fetch(url):
    request = Request(
        url,
        headers={"User-Agent": "publication-review/1.0", "Accept-Encoding": "identity"},
    )
    try:
        with build_opener(WebRedirects).open(request, timeout=45) as response:
            data = response.read(LIMIT + 1)
            return data, response.headers.get_content_type()
    except (URLError, OSError) as exc:
        code = getattr(exc, "code", None)
        if code in (401, 403):
            raise ValueError(
                f"来源要求登录、人工验证或未开放下载（HTTP {code}），请在浏览器下载有权访问的 PDF，再传入本地路径"
            ) from None
        raise ValueError(
            f"无法获取论文（HTTP {code}）"
            if code
            else "无法连接论文来源，请改用本地文件"
        ) from None


def section_heading(line):
    if COMMON.fullmatch(line):
        return 1, line.rstrip(".:：")
    match = NUMBERED.fullmatch(line) or JOINED.fullmatch(line)
    if match:
        number, title = match.groups()
        if (
            len(title.split()) <= 10
            and not re.search(r"[;!?。！？=]|[.,:]$", title)
            and (
                COMMON.fullmatch(title) or title[0].isupper() or not title[0].isascii()
            )
        ):
            return number.count(".") + 1, title
    if re.fullmatch(r"(?i)appendix\s+[a-z](?:[.: ]+.{1,65})?", line):
        return 1, line
    return None


def sectioned_text(text, mode, *, require_intro=False):
    """Convert stand-alone section headings to Markdown levels in extraction order."""
    if not require_intro and re.search(r"(?m)^\s*#{1,6}\s+.+", text):
        return markdown(text, mode)
    lines = text.splitlines()
    marked = []
    intro_seen = end_seen = False
    for i, raw in enumerate(lines):
        line = raw.strip()
        if re.fullmatch(NUMBER + r"[.)]?", line) and i + 1 < len(lines):
            candidate = line + " " + lines[i + 1].strip()
            heading = section_heading(candidate)
            if heading:
                lines[i + 1] = candidate
                continue
        heading = section_heading(line)
        if heading:
            depth, title = heading
            if re.fullmatch(INTRO, title, re.IGNORECASE):
                intro_seen = True
            elif intro_seen and depth == 1:
                end_seen = True
            marked.append("#" * depth + " " + title)
        else:
            marked.append(raw)
    if require_intro and not (intro_seen and end_seen):
        raise ValueError(
            "PDF 中无法可靠定位引言和下一节，请提供带章节标题的 Markdown 或结构化 JSON"
        )
    if intro_seen:
        return markdown("\n".join(marked), mode)
    return markdown(text, mode)


def pdf_text(pages):
    """Omit recurring running headers and the first-page correspondence footnote."""
    split = [
        [line.strip() for line in page.splitlines() if line.strip()] for page in pages
    ]

    def running_key(line):
        return re.sub(r"^\d+\s+|\s+\d+$", "", line).strip()

    counts = Counter(
        key
        for lines in split
        for key in {running_key(s) for s in lines[:3] + lines[-3:]}
    )
    text, removed = [], []
    for page_index, lines in enumerate(split):
        if page_index == 0:
            # Contact blocks at the foot of the title page may follow the first
            # introduction paragraph. Keep scientific text preceding the block.
            start = next(
                (
                    i
                    for i, line in enumerate(lines)
                    if re.search(r"(?i)\bintroduction\s*$|引言$", line)
                ),
                None,
            )
            if start is not None:
                email = next(
                    (
                        i
                        for i in range(max(start + 1, len(lines) - 12), len(lines))
                        if re.fullmatch(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", lines[i])
                    ),
                    None,
                )
                if email is not None and not any(
                    COMMON.fullmatch(line) for line in lines[email + 1 :]
                ):
                    begin = email
                    while (
                        begin > start + 1
                        and len(lines[begin - 1].split()) <= 6
                        and not re.search(r"[.!?。]$", lines[begin - 1])
                    ):
                        begin -= 1
                    removed.extend(lines[begin:])
                    lines = lines[:begin]
        for i, line in enumerate(lines):
            edge = i < 3 or i >= len(lines) - 3
            if re.fullmatch(r"\d{1,4}", line) and (i == 0 or i == len(lines) - 1):
                continue
            if (
                edge
                and counts[running_key(line)] >= 2
                and (not section_heading(line) or re.search(r"^\d+\s+|\s+\d+$", line))
            ):
                removed.append(line)
                continue
            text.append(line)
        text.append("")
    return "\n".join(text), "\n".join(dict.fromkeys(removed))


def pdf_paper(raw, mode):
    try:
        pdf = PdfReader(io.BytesIO(raw), strict=False)
        if pdf.is_encrypted and not pdf.decrypt(""):
            raise ValueError("请先解密 PDF 再提交")
        if len(pdf.pages) > 300:
            raise ValueError("单篇 PDF 最多支持 300 页")
        pages = []
        for page in pdf.pages:
            text = page.extract_text() or ""
            pages.append(text)
        metadata = pdf.metadata
    except (PyPdfError, KeyError, IndexError, TypeError, RecursionError, OSError):
        raise ValueError(
            "无法提取 PDF 的文本层，请提供可复制文字的 PDF 或 Markdown"
        ) from None
    if not any(page.strip() for page in pages):
        raise ValueError("PDF 没有可读文本层，请先做 OCR 或提供文本")
    text, removed = pdf_text(pages)
    paper = sectioned_text(text.replace("\u00ad", ""), mode, require_intro=True)
    paper["front"] = paper.get("front", "") + "\n" + removed
    author = getattr(metadata, "author", None)
    if (
        isinstance(author, str)
        and author.strip()
        and not re.fullmatch(
            r"(?i)anonymous(?: authors?)?|匿名(?:作者)?", author.strip()
        )
    ):
        paper["front"] = "Authors: " + author + "\n" + paper.get("front", "")
        paper["known_identities"] = [
            s.strip() for s in re.split(r";|,|\s+and\s+", author) if len(s.strip()) >= 3
        ]
    return paper


def parse_document(raw, suffix, kind, mode):
    if len(raw) > LIMIT:
        raise ValueError("单篇文件超过 48 MiB")
    if raw.lstrip()[:5] == b"%PDF-" or suffix == ".pdf" or kind == "application/pdf":
        return pdf_paper(raw, mode)
    if suffix == ".tex" or kind in (
        "text/x-tex",
        "application/x-tex",
        "application/x-latex",
    ):
        raise ValueError("请下载 LaTeX 工程，在本地传入主 .tex 文件")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("文档无法按 UTF-8 解码，请提供 PDF 或 UTF-8 文本") from None
    if kind == "text/html" or re.match(
        r"\s*<(?:!doctype\s+html|html)\b", text, re.IGNORECASE
    ):
        raise ValueError("该链接返回网页，请提供 PDF 或文档直链")
    if suffix == ".json" or kind == "application/json" or text.lstrip().startswith("{"):
        return json.loads(text)
    if suffix in (".md", ".txt", ".markdown") or kind in (
        "text/plain",
        "text/markdown",
    ):
        return sectioned_text(text, mode)
    raise ValueError("支持 PDF、本地 LaTeX、UTF-8 Markdown、TXT 和结构化 JSON")


def load_input(value, mode, cache, offline):
    if isinstance(value, dict):
        return value
    if not isinstance(value, (str, Path)):
        raise TypeError("请提供稿件路径、论文链接、引言文字或结构化稿件")
    if isinstance(value, str) and value.lstrip().startswith("{"):
        return json.loads(value)
    if isinstance(value, str) and (
        "\n" in value
        or len(value) > 2048
        and not value.startswith(("https://", "http://"))
    ):
        return sectioned_text(value, mode)
    literal = str(value).strip()
    path = Path(literal).expanduser()
    if isinstance(value, str):
        # An existing local filename takes precedence over a bare identifier.
        local = len(literal.encode()) < 250 and path.is_file()
        url = None if local else document_url(literal)
        if url:
            cached = cache / "documents" / (sha(url) + ".json")
            if offline:
                if not cached.is_file():
                    raise ValueError("离线缓存中没有此链接的稿件，请提供本地文件")
                saved = json.loads(cached.read_bytes())
                fingerprint = saved.get("sha256") if isinstance(saved, dict) else None
                if not isinstance(fingerprint, str) or not re.fullmatch(
                    r"[0-9a-f]{64}", fingerprint
                ):
                    raise ValueError("离线稿件回执无效")
                data = (cached.parent / fingerprint).read_bytes()
                if digest(data) != saved["sha256"]:
                    raise ValueError("离线稿件指纹不符")
                return parse_document(data, saved["suffix"], saved["type"], mode)
            data, kind = fetch(url)
            suffix = Path(urlsplit(url).path).suffix.lower()
            paper = parse_document(data, suffix, kind, mode)
            fingerprint = digest(data)
            write_bytes(cached.parent / fingerprint, data)
            dump(cached, {"sha256": fingerprint, "type": kind, "suffix": suffix})
            return paper
        if (
            not local
            and re.search(r"\s", literal)
            and path.suffix.lower()
            not in (".pdf", ".tex", ".json", ".md", ".txt", ".markdown")
        ):
            return sectioned_text(literal, mode)
    if path.suffix.lower() == ".tex":
        from .latex import latex_paper

        return latex_paper(path, mode, LIMIT)
    if path.stat().st_size > LIMIT:
        raise ValueError("单篇文件超过 48 MiB")
    with path.open("rb") as handle:
        return parse_document(handle.read(LIMIT + 1), path.suffix.lower(), "", mode)
