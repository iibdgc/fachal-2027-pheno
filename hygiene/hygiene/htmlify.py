"""Minimal Markdown -> HTML for the documents this pipeline generates (no external package).
Handles the subset used: headings, pipe tables, lists, bold/italic, inline code, links."""
from __future__ import annotations

import html
import re

_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_EM = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")
_CODE = re.compile(r"`([^`]+)`")

CSS = """
body { font-family: -apple-system, 'Segoe UI', Roboto, sans-serif; max-width: 1100px;
       margin: 2rem auto; padding: 0 1rem; color: #1a1a1a; line-height: 1.5; }
h1, h2, h3, h4 { color: #14213d; line-height: 1.25; }
h1 { border-bottom: 2px solid #14213d; padding-bottom: .3rem; }
h2 { margin-top: 1.8rem; }
table { border-collapse: collapse; width: 100%; margin: .8rem 0; font-size: .92em; }
th, td { border: 1px solid #ccc; padding: .4rem .6rem; text-align: left; vertical-align: top; }
th { background: #eef1f6; }
tr:nth-child(even) td { background: #f7f8fa; }
li { margin: .15rem 0; }
code { background: #f0f1f3; padding: .1rem .3rem; border-radius: 3px; font-size: .9em; }
"""


def inline(t: str) -> str:
    parts = t.split("`")
    out = []
    for i, p in enumerate(parts):
        if i % 2:
            out.append(f"<code>{p}</code>")
        else:
            p = _LINK.sub(r'<a href="\2">\1</a>', p)
            p = _BOLD.sub(r"<strong>\1</strong>", p)
            p = _EM.sub(r"<em>\1</em>", p)
            out.append(p)
    return "".join(out)


def _cells(line: str) -> list:
    line = line.strip().replace("\\|", "\x00")
    t = [c.strip().replace("\x00", "|") for c in line.strip("|").split("|")]
    return t


def _is_sep(cells: list) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c != "")


def md_to_html(md: str, title: str) -> str:
    lines = md.replace("\r\n", "\n").split("\n")
    body, i, n = [], 0, len(lines)
    while i < n:
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        m = re.match(r"#{1,6}\s+(.*)", s)
        if m:
            lvl = len(s) - len(s.lstrip("#"))
            body.append(f"<h{lvl}>{inline(html.escape(m.group(1)))}</h{lvl}>")
            i += 1
            continue
        if s.startswith("|") and i + 1 < n and _is_sep(_cells(lines[i + 1])):
            head = _cells(s)
            rows = []
            i += 2
            while i < n and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            body.append("<table><thead><tr>" +
                        "".join(f"<th>{inline(html.escape(c))}</th>" for c in head) +
                        "</tr></thead><tbody>")
            for r in rows:
                r = r + [""] * (len(head) - len(r))
                body.append("<tr>" + "".join(
                    f"<td>{inline(html.escape(c))}</td>" for c in r[:len(head)]) + "</tr>")
            body.append("</tbody></table>")
            continue
        if re.match(r"([-*]|\d+\.)\s+", s):
            body.append("<ul>" if s[0] in "-*" else "<ol>")
            while i < n and re.match(r"([-*]|\d+\.)\s+", lines[i].strip()):
                body.append("<li>" + inline(html.escape(lines[i].strip()[2:])) + "</li>")
                i += 1
            body.append("</ul>" if body[-1].startswith("<li>") else "</ol>")
            body[-2] = "<ol>" if s[0].isdigit() else body[-2]
            continue
        para = []
        while i < n and lines[i].strip() and not lines[i].strip().startswith(("#", "|")) \
                and not re.match(r"([-*]|\d+\.)\s+", lines[i].strip()):
            para.append(html.escape(lines[i].rstrip()))
            i += 1
        body.append("<p>" + "<br>".join(inline(p) for p in para) + "</p>")
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head>"
            f"<body><h1>{html.escape(title)}</h1>" + "\n".join(body) + "</body></html>")
