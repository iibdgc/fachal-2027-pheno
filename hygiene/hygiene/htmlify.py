"""Minimal Markdown -> HTML for the documents this pipeline generates (no external package).
Handles the subset used: headings, pipe tables, lists, bold/italic, inline code, links.

md_to_html(md, title)  -> one standalone page
bundle_html(items, title) -> many docs in ONE tabbed file (items = [(id, label, markdown), ...])
"""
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
.tblwrap { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; margin: .8rem 0; font-size: .92em; min-width: 560px; }
th, td { border: 1px solid #ccc; padding: .4rem .6rem; text-align: left; vertical-align: top; }
th { background: #eef1f6; }
tr:nth-child(even) td { background: #f7f8fa; }
li { margin: .15rem 0; }
code { background: #f0f1f3; padding: .1rem .3rem; border-radius: 3px; font-size: .9em; }
"""

BUNDLE_EXTRA = """
#tabs { position: sticky; top: 0; z-index: 10; background: #fff;
        display: flex; flex-wrap: wrap; gap: .25rem; padding: .5rem 0;
        margin-bottom: 1rem; border-bottom: 2px solid #14213d; }
#tabs a { text-decoration: none; color: #14213d; background: #eef1f6;
          padding: .3rem .8rem; border-radius: 4px; font-size: .95em; }
#tabs a.active { background: #14213d; color: #fff; }
.page { display: none; }
.page.active { display: block; }
.page > h1 { margin-top: .4rem; }
"""

_JS = """
var pages=[].slice.call(document.querySelectorAll('.page')),
    tabs=[].slice.call(document.querySelectorAll('#tabs a'));
function show(id){
  var k; for(k=0;k<pages.length;k++) if(pages[k].id===id) break;
  if(k===pages.length) id=pages[0].id;              /* unknown/empty hash -> first tab */
  for(k=0;k<pages.length;k++) pages[k].className=pages[k].id===id?'page active':'page';
  for(k=0;k<tabs.length;k++) tabs[k].className=tabs[k].getAttribute('data-t')===id?'active':'';
  if(location.hash.slice(1)!==id) history.replaceState(null,'',id);
  window.scrollTo(0,0);
}
for(var j=0;j<tabs.length;j++)
  tabs[j].addEventListener('click',function(e){e.preventDefault();show(this.getAttribute('data-t'));});
window.addEventListener('hashchange',function(){show(location.hash.slice(1));});
show(location.hash.slice(1));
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


def md_body(md: str) -> str:
    """Markdown -> inner HTML only (no <html>/<head>/wrapper, no title)."""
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
            body.append('<div class="tblwrap"><table><thead><tr>' +
                        "".join(f"<th>{inline(c)}</th>" for c in head) +
                        "</tr></thead><tbody>")
            for r in rows:
                r = r + [""] * (len(head) - len(r))
                body.append("<tr>" + "".join(
                    f"<td>{inline(c)}</td>" for c in r[:len(head)]) + "</tr>")
            body.append("</tbody></table></div>")
            continue
        if re.match(r"([-*]|\d+\.)\s+", s):
            body.append("<ul>" if s[0] in "-*" else "<ol>")
            while i < n and re.match(r"([-*]|\d+\.)\s+", lines[i].strip()):
                body.append("<li>" + inline(html.escape(lines[i].strip()[2:])) + "</li>")
                i += 1
            body.append("</ul>" if body[-1] == "<li>" + list(body)[-1][4:] or True else "</ol>")
            body[-2] = "<ol>" if s[0].isdigit() else body[-2]
            continue
        para = []
        while i < n and lines[i].strip() and not lines[i].strip().startswith(("#", "|")) \
                and not re.match(r"([-*]|\d+\.)\s+", lines[i].strip()):
            line_raw = lines[i].rstrip()
            # Preserve raw HTML (e.g., <span> tags) without escaping
            if "<span" in line_raw:
                para.append(line_raw)
            else:
                para.append(html.escape(line_raw))
            i += 1
        body.append("<p>" + "<br>".join(inline(p) for p in para) + "</p>")
    return "\n".join(body)


def md_to_html(md: str, title: str) -> str:
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head>"
            f"<body>{md_body(md)}</body></html>")


def bundle_html(items: list[tuple[str, str, str]], title: str = "Review packet") -> str:
    """items: (section_id, tab_label, markdown) in tab order. Returns one tabbed page;
    #section_id deep links work (e.g. packet.html#open_questions)."""
    nav = "".join(f'<a href="#{i}" data-t="{i}">{html.escape(label)}</a>'
                  for i, label, _md in items)
    pages = "".join(f'<section class="page" id="{i}">{body}</section>'
                    for i, _label, body in ((i, l, md_body(md)) for i, l, md in items))
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<title>{html.escape(title)}</title><style>{CSS}{BUNDLE_EXTRA}</style></head>"
            f"<body><nav id='tabs'>{nav}</nav>{pages}<script>{_JS}</script></body></html>")
