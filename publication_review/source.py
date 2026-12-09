"""Read one local text manuscript and prepare separate, numbered views."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .model import TYPES, canonical, sha

# Chinese punctuation can separate a URL from the next sentence without a space.
URL = re.compile(
    r"(?i)(?:https?://|www\.|(?<![\w.])(?:[\w-]+\.)+"
    r"(?:org|com|edu|net|io|ai|co|dev|ac\.[a-z]{2}|cn|uk|de|fr)(?=/|\b))"
    r'[^\s<>{}\[\]"\\。，、；：！？（）“”‘’「」『』《》【】…]*'
)
OWN = re.compile(
    r"(?i)(?:\bour (?:source code|code|repository|project(?: page| website)?|implementation|data and code)\b"
    r"|\b(?:the )?(?:code|implementation|project page) (?:is |are |can be )?(?:publicly )?(?:available|released|found)\b"
    r"|\bwe (?:release|publish|open.source) (?:our|the) (?:code|project|implementation)\b"
    r"|本(?:文|研究|项目).{0,12}(?:代码|主页))(?:\s+(?:is|are|can|be|publicly|available|released|found|here|at|on|github))*[\s:：,\[\]()<>]*$"
)
OWN_AFTER = re.compile(
    r"(?i)^\s*[,，(（*\[]\s*(?:our (?:code|project|implementation|repository)|本(?:文|项目)(?:代码|主页))\b"
)
MARKERS = [
    (
        r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?im:^\s*(?:authors?|affiliations?|作者|单位)\s*[:：]\s*(?!anonymous|匿名)\S)",
        "检测到作者、单位或邮箱标记",
    ),
    (
        r"(?im:^\s*[#\s\d.]*acknowledg[e]?ments?\s*[:.]?\s*$)|\b(?:we (?:thank|acknowledge)|corresponding author|work (?:was )?(?:done|performed) (?:during|while)|(?:supported|funded) by (?:a |the )?(?:grant|NSF|NIH|ERC))\b|(?:^|\n)[#\s]*致谢(?:\s|$)|(?:基金|资助)编号",
        "检测到致谢、资助或作者脚注",
    ),
    (
        r"(?m:^\s*(?:department of |school of |university of |[\w -]{2,55} university(?:\s*[,;\d]|\s*$)))|\b(?:NSF|NIH|ERC|NSFC)[ -](?:[A-Za-z]{2,6}[- ]?)?\d{4,}\b",
        "检测到单位行或基金编号",
    ),
    (
        r"(?im:^\s*(?:published (?:as|at|in)|accepted (?:as|at|to|for presentation)|camera[- ]ready (?:copy|version)|to appear (?:in|at))\b)|\b(?:our (?:paper|work)|this (?:paper|submission)) (?:was|has been|is) accepted\b|(?:本文|本稿).{0,8}已(?:被)?录用",
        "检测到可能透露本稿发表或录用状态的文字",
    ),
]
INTRO_TITLE = re.compile(r"(?i)^(?:introduction|引言|绪论)\b")
HEAD = re.compile(r"(?m)^[ \t]*(#{1,6})[ \t]+(.+?)[ \t]*$")
EVIDENCE_SECTION = re.compile(
    r"(?i)method|approach|model|theor|analy|experiment|result|evaluat|proof|setting|benchmark|framework|方法|理论|分析|实验|结果|评测|证明"
)
END_SECTION = re.compile(
    r"(?i)conclu|discussion|limitation|summary|结论|总结|讨论|局限"
)


def excerpts(text):
    """Return character slices. Break very long sentences into 42-word pieces."""
    boundaries = [
        m.end() for m in re.finditer(r'(?<=[.!?])\s+(?=[A-Z0-9“"(\[])|\n\s*\n', text)
    ]
    spans = []
    start = 0
    for end in [*boundaries, len(text)]:
        words = list(re.finditer(r"\S+", text[start:end]))
        for n in range(0, len(words), 42):
            spans.append(
                (
                    start + words[n].start(),
                    start + words[min(n + 41, len(words) - 1)].end(),
                )
            )
        start = end
    return spans


def normalized_urls(text):
    return re.sub(r"(?i)(https?)\s*:\s*/\s*/\s*", r"\1://", text)


def mask(text):
    def hide(m):
        clean = m[0].rstrip(".,;:!?)")
        return "[URL]" + m[0][len(clean) :]

    return URL.sub(hide, normalized_urls(text))


def reasons(text, identities, own_urls):
    result = [label for pattern, label in MARKERS if re.search(pattern, text, re.I)]
    if any(
        re.search(r"(?<!\w)" + re.escape(v) + r"(?!\w)", text, re.I) for v in identities
    ):
        result.append("命中本稿声明的作者或单位")
    clean = normalized_urls(text)
    for link in URL.finditer(clean):
        address = link[0].rstrip(".,;)").lower()
        url = address if "://" in address else "//" + address
        if urlsplit(url).hostname == "anonymous.4open.science":
            continue
        before = clean[max(0, link.start() - 130) : link.start()]
        after = clean[link.start() + len(address) : link.end() + 80]
        # A third-party link is allowed. Ownership is checked before masking.
        if (
            OWN.search(before.replace("[", "").replace("]", ""))
            or OWN_AFTER.search(after)
            or any(
                address.rstrip("/") == v.lower().rstrip("/")
                or address.startswith(v.lower().rstrip("/") + "/")
                for v in own_urls
            )
        ):
            result.append("检测到投稿人自有的可识别项目链接")
            break
    return list(dict.fromkeys(result))


def clean_title(s):
    return re.sub(
        r"^\s*(?:\d+(?:\.\d+)*[.)]?\s+|[一二三四五六七八九十]+[、.]\s*)", "", s
    ).strip()


def markdown(text, mode):
    matches = list(HEAD.finditer(text))
    idx = next(
        (i for i, m in enumerate(matches) if INTRO_TITLE.search(clean_title(m[2]))),
        None,
    )
    if idx is None:
        if mode == "full" or matches:
            raise ValueError(
                "请用 Markdown 标题标明 Introduction / 引言，或用 JSON 显式提供 introduction"
            )
        return {"introduction": text}
    m = matches[idx]
    end = next(
        (
            i
            for i in range(idx + 1, len(matches))
            if len(matches[i][1]) <= len(m[1])
            or main_heading(clean_title(matches[i][2]))
        ),
        len(matches),
    )
    stop = matches[end].start() if end < len(matches) else len(text)
    paper = {"front": text[: m.start()], "introduction": text[m.end() : stop].strip()}
    if mode == "full":
        paper["body"] = []
        for i in range(end, len(matches)):
            h = matches[i]
            content = text[
                h.end() : matches[i + 1].start() if i + 1 < len(matches) else len(text)
            ].strip()
            for paragraph in re.split(r"\n\s*\n", content):
                if paragraph.strip():
                    paper["body"].append({"section": h[2], "text": paragraph.strip()})
    return paper


def load_input(path, mode):
    path = Path(path)
    if path.suffix.lower() == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    if path.suffix.lower() not in (".md", ".txt"):
        raise ValueError("支持 UTF-8 JSON、Markdown 或仅含引言的 TXT")
    return markdown(path.read_text(encoding="utf-8"), mode)


def text_problem(s):
    if not s.strip():
        return "未提供可读文本"
    if len(s.strip()) < 40:
        return "可读文本过短，无法辨认科学主张"
    if s.count("\ufffd") > max(3, len(s) // 300) or "\x00" in s:
        return "文本明显损坏"
    return ""


def main_heading(s):
    return bool(
        re.match(
            r"(?i)^(?:methods?|methodology|experiments?|results?|proofs?|conclusions?|discussion|references|方法|实验|结果|结论|参考文献)(?:$|\s|[:：])",
            s,
        )
    )


def foreign_intro_heading(line):
    s = line.strip()
    title = clean_title(s.lstrip("#").strip())
    if s.startswith("#") or title != s:
        return main_heading(title)
    return main_heading(title) and len(title.rstrip(":：.").split()) == 1


def check(raw, identities, urls, limitations):
    identity = reasons(raw, identities, urls)
    return dict(
        anonymity="blocked" if identity else "screened",
        completeness="blocked" if limitations else "screened",
        notes=identity
        + limitations
        + ["筛查范围为所给文字、显式身份标记和已提供的身份线索。"],
    )


def off():
    return dict(anonymity="not_requested", completeness="not_requested", notes=[])


def blocked(checks):
    return "blocked" in (checks["anonymity"], checks["completeness"])


@dataclass
class Source:
    ident: str
    paper_type: str
    intro: dict
    targets: dict
    body: dict
    sections: dict
    intro_check: dict
    body_check: dict


def prepare(paper, mode):
    if mode not in ("intro", "full"):
        raise ValueError("mode 需要是 intro 或 full")
    permitted = {
        "front",
        "introduction",
        "body",
        "paper_type",
        "known_identities",
        "own_urls",
    }
    if not isinstance(paper, dict) or set(paper) - permitted:
        raise ValueError("稿件 JSON 包含未知字段")
    intro = paper.get("introduction", "")
    front = paper.get("front", "")
    typ = paper.get("paper_type", "unknown")
    if not isinstance(intro, str) or not isinstance(front, str) or typ not in TYPES:
        raise ValueError("引言、首页或稿件类型格式不正确")
    identities = paper.get("known_identities", [])
    urls = paper.get("own_urls", [])
    if not all(
        isinstance(v, list) and all(isinstance(s, str) and s.strip() for s in v)
        for v in (identities, urls)
    ):
        raise ValueError("known_identities 和 own_urls 须为非空字符串的列表")
    problem = text_problem(intro)
    limitations = [problem] if problem else []
    if any(foreign_intro_heading(line) for line in intro.splitlines()):
        limitations.append("引言字段含其他主文章节标题，请划清引言边界")
    if re.search(
        r"(?m)^[A-Z][a-zA-Z'’-]+(?:[ \t]+[A-Z]\.)?[ \t]+[A-Z][a-zA-Z'’-]+(?:\s*[,¹²*†]|[ \t]*$)",
        front,
    ):
        limitations_front = ["首页有疑似实名署名行"]
    else:
        limitations_front = []
    ic = check(front + "\n" + intro, identities, urls, limitations)
    if limitations_front:
        ic["anonymity"] = "blocked"
        ic["notes"].extend(limitations_front)
    intro = mask(intro)
    ib = {f"I{i:04d}": intro[a:b] for i, (a, b) in enumerate(excerpts(intro), 1)}
    body = {}
    sections = {}
    bc = off()
    if mode == "full":
        rows = paper.get("body", [])
        malformed = False
        if not isinstance(rows, list):
            rows = []
            malformed = True
        raw = []
        for i, row in enumerate(rows, 1):
            if (
                not isinstance(row, dict)
                or set(row) != {"section", "text"}
                or any(not isinstance(x, str) for x in row.values())
            ):
                malformed = True
                continue
            k = f"B{i:04d}"
            raw.append(row["section"] + "\n" + row["text"])
            body[k] = mask(row["text"])
            sections[k] = mask(row["section"])
        joined = "\n\n".join(raw)
        problem = text_problem("\n".join(body.values()))
        lim = [problem] if problem else []
        if malformed:
            lim.append("每个正文块需要 section 与 text 两个字符串")
        if not any(
            re.search(
                r"(?i)result|experiment|empirical|proof|theorem|derivation|analysis|finding|evaluation|实验|结果|定理|推导|证明|分析|评测",
                s,
            )
            for s in sections.values()
        ):
            lim.append("缺少可辨认的实验、评测、理论结果或证明章节")
        if (
            any(not x.strip() for x in body.values())
            or not any(EVIDENCE_SECTION.search(h) for h in sections.values())
            or not any(END_SECTION.search(h) for h in sections.values())
        ):
            lim.append("正文需要可读的方法、理论或实证材料，以及结论或讨论章节")
        for s in body.values():
            rows_table = [
                line.strip().strip("|").split("|")
                for line in s.splitlines()
                if line.lstrip().startswith("|")
            ]
            if rows_table and len({len(cells) for cells in rows_table}) > 1:
                lim.append("表格列数不一致，须用可核对的原表替换")
                break
        bc = check(front + "\n" + joined, identities, urls, lim)
        bc["notes"].append(
            "核查可读正文、表格和随文附录文本。图片、外部附件与证明正确性需另行核对。"
        )
    # A body revision changes its reader request fingerprint, while the same
    # anonymous introduction remains joinable across the two product modes.
    return Source(sha(canonical(ib))[:24], typ, ib, ib, body, sections, ic, bc)
