#!/usr/bin/env python3
"""核对 PDF 目录页码与正文标题的印刷页码（页脚页码）。r3：含目录续页；按页脚印刷页码而非物理页序比较。"""
from __future__ import annotations
import json, re, sys
from pathlib import Path
from pdf_safe import open_pdf, footer_labels
from check_layout import heading_pages_in_pdf

LINE = re.compile(r"(.+?)(?:\s*[\.·．…⋯\s]{2,}\s*|\t+)(\d+)\s*$")
LEADER = re.compile(r"(?:[.·．…⋯]\s*){2,}|\t")
TOC_TITLE = re.compile(r"^\s*目\s*录(?:\s*[（(]续[）)])?\s*$", re.M)


def _page_entries(text: str) -> list[dict]:
    entries = []
    for line in text.splitlines():
        line = line.strip()
        if not line or TOC_TITLE.fullmatch(line):
            continue
        match = LINE.fullmatch(line)
        if not match:
            continue
        title = re.sub(r"\s+", " ", match.group(1).strip())
        number = int(match.group(2))
        if not title or not re.search(r"[\w\u4e00-\u9fff]", title) or number < 1:
            continue
        entries.append({"text": title, "page": number, "has_leader": bool(LEADER.search(line))})
    return entries


def _locate_toc_pages(texts: list[str]) -> list[int]:
    """Use front TOC content, never the first Arabic footer, as the boundary."""
    explicit = [i for i, text in enumerate(texts) if TOC_TITLE.search(text[:400])]
    if explicit:
        first = explicit[0]
    else:
        # A PDF may omit the title while retaining a recognizable leader group.
        first = next((i for i, text in enumerate(texts)
                      if sum(e["has_leader"] for e in _page_entries(text)) >= 3), None)
    if first is None:
        return []
    pages = [first]
    for i in range(first + 1, len(texts)):
        # Even one short leader line can be the final continuation page. Stop
        # at the first body page; do not include later embedded document TOCs.
        if TOC_TITLE.search(texts[i][:400]) or any(e["has_leader"] for e in _page_entries(texts[i])):
            pages.append(i)
        else:
            break
    return pages


class _ExcludedTocPage:
    def get_text(self, *args, **kwargs):
        return ""

    def search_for(self, text):
        return []


class _BodySearchView:
    """Keep the shared heading lookup while excluding every detected TOC page.

    Its own leader-density heuristic cannot identify a one-entry continuation;
    a TOC reference must never serve as proof that its body heading exists.
    """
    def __init__(self, pdf, excluded):
        self.pdf, self.excluded = pdf, set(excluded)

    def __iter__(self):
        for i, page in enumerate(self.pdf):
            yield _ExcludedTocPage() if i in self.excluded else page


def verify(pdf_path: Path, out: Path | None = None) -> dict:
    pdf = open_pdf(pdf_path)
    try:
        labs = footer_labels(pdf_path)
        texts = [page.get_text("text") or "" for page in pdf]
        toc_pages = _locate_toc_pages(texts)
        entries = [{"text": entry["text"], "page": entry["page"], "toc_pdf_page": i + 1}
                   for i in toc_pages for entry in _page_entries(texts[i])]
        phys = heading_pages_in_pdf(_BodySearchView(pdf, toc_pages), [{"text": e["text"]} for e in entries])
        label_of = {l["page"]: (l["n"] if l["kind"] == "arabic" else None) for l in labs}
        rows, ok = [], 0
        for entry in entries:
            physical = phys.get(entry["text"])
            printed = label_of.get(physical) if physical else None
            match = printed is not None and printed == entry["page"]
            ok += match
            rows.append({"title": entry["text"], "toc_page": entry["page"], "actual_printed_page": printed,
                         "actual_pdf_page": physical, "match": match})
        toc_kinds = {l["kind"] for l in labs if l["page"] - 1 in toc_pages and l["kind"]}
        mode = ("continuous_arabic" if toc_kinds == {"arabic"} else
                "roman_front_matter" if toc_kinds == {"roman"} else "unknown_or_mixed")
        report = {
            "pdf": str(pdf_path), "toc_pdf_pages": [i + 1 for i in toc_pages],
            "front_matter_pages": max(toc_pages) + 1 if toc_pages else 0,
            "pagination_mode": mode, "n_toc": len(entries), "n_match": ok,
            "accuracy": (ok / len(entries)) if entries else None,
            "passed": bool(entries) and ok == len(entries),
            "pages": pdf.page_count, "landscape_pages": len(pdf.landscape_pages), "rows": rows,
        }
        if not entries:
            report["failure_reason"] = "未定位到非空目录，不能以0条自判通过"
    finally:
        pdf.close()
    out = out or Path(pdf_path).with_suffix(".toc_verify.json")
    Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main(pdf_path: Path):
    r = verify(pdf_path)
    print(json.dumps({k: v for k, v in r.items() if k != "rows"}, ensure_ascii=False, indent=2))
    bad = [x for x in r["rows"] if not x["match"]]
    if bad:
        print("mismatches", json.dumps(bad[:20], ensure_ascii=False, indent=2))
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
