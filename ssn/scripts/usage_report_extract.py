#!/usr/bin/env python3
"""One-off: extract the tables of the hand-written usage report into ssn/usage/data/report.json.

Also writes ssn/usage/template.html: the page with each table replaced by a placeholder.

Run once, when the usage report moved from hand-written HTML to data + generator
(usage_report.py). After that, ssn/usage/data/report.json is the file edited by hand, and this
script is kept only to show how its first version was obtained from ssn/usage/index.html.

Nothing is dropped: every cell is kept as "inline" content (strings, {"text", "href"} for a
link, "\\n" for a line break), every name listed in the term usage table is kept as written
(even where it does not match an identifier of the dataset and ontology tables), and rows
appear in their original order, duplicates included. `usage_report.py --check` lists the
inconsistencies instead of fixing them silently.

Usage: python3 ssn/scripts/usage_report_extract.py [ssn/usage/index.html] [ssn/usage/data/report.json]
"""
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = "https://www.w3.org/TR/vocab-ssn-2023#dfn-"


class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []

    def find_all(self, tag):
        for c in self.children:
            if isinstance(c, Node):
                if c.tag == tag:
                    yield c
                yield from c.find_all(tag)

    def text(self):
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)


class Builder(HTMLParser):
    VOID = {"br", "meta", "link", "img", "hr", "input"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.cur = Node("root", [])

    def handle_starttag(self, tag, attrs):
        if tag in ("td", "th", "tr") and self.cur.tag == tag:  # an unclosed cell or row
            self.cur = self.cur.parent
        if tag == "tr" and self.cur.tag in ("td", "th"):
            self.cur = self.cur.parent.parent
        n = Node(tag, attrs, self.cur)
        self.cur.children.append(n)
        if tag not in self.VOID:
            self.cur = n

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def inline(node) -> list:
    """Cell content as a list of strings, {"text", "href"} and "\\n"."""
    out = []

    def walk(n):
        for c in n.children:
            if isinstance(c, str):
                out.append(c)
            elif c.tag == "br":
                out.append("\n")
            elif c.tag == "a":
                out.append({"text": re.sub(r"\s+", " ", c.text()).strip(), "href": c.attrs.get("href", "")})
            else:
                walk(c)
    walk(node)
    norm = []
    for x in out:
        if isinstance(x, str) and x != "\n":
            x = re.sub(r"\s+", " ", x)
            if norm and isinstance(norm[-1], str) and norm[-1] != "\n":
                norm[-1] += x
                continue
        norm.append(x)
    # trim spaces at the ends and around line breaks
    for i, x in enumerate(norm):
        if isinstance(x, str) and x != "\n":
            if i == 0 or norm[i - 1] == "\n":
                x = x.lstrip()
            if i == len(norm) - 1 or norm[i + 1] == "\n":
                x = x.rstrip()
            norm[i] = x
    return [x for x in norm if x != ""]


def plain(cell: list) -> str:
    return " ".join((x if isinstance(x, str) else x["text"]) for x in cell if x != "\n").strip()


def table(root, tid):
    t = next(t for t in root.find_all("table") if t.attrs.get("id") == tid)
    rows = []
    for tbody in t.find_all("tbody"):
        loose = []  # cells written without their <tr> (D24 in the hand-written page)
        for c in tbody.children:
            if not isinstance(c, Node):
                continue
            if c.tag in ("td", "th"):
                loose.append(c)
                continue
            if c.tag == "tr":
                cells = [x for x in c.children if isinstance(x, Node) and x.tag in ("td", "th")]
                if loose:
                    rows.append(loose)
                    loose = []
                rows.append(cells)
        if loose:
            rows.append(loose)
    return rows


def entries(root, tid, edition, kind):
    out = []
    for cells in table(root, tid):
        if not cells:
            continue
        label = inline(cells[0])
        e = {"id": plain(label), "edition": edition}
        if "\n" in label:
            e["label"] = label
        e[kind] = inline(cells[1]) if len(cells) > 1 else []
        e["source"] = inline(cells[2]) if len(cells) > 2 else []
        out.append(e)
    return out


def names(cell: list) -> list | str:
    s = plain(cell)
    if s in ("-", "–"):
        return "-"
    return [x.strip() for x in s.split(",") if x.strip()]


def term_usage(root):
    modules = []
    for cells in table(root, "term-usage"):
        if len(cells) == 1 and cells[0].tag == "th":
            modules.append({"module": plain(inline(cells[0])).replace("Module: ", ""), "rows": []})
            continue
        terms = []
        items = cells[0].children
        flat = []

        def walk(n):
            for c in n.children:
                if isinstance(c, str):
                    flat.append(c)
                elif c.tag == "a":
                    flat.append(c)
                else:
                    walk(c)
        walk(cells[0])
        for i, x in enumerate(flat):
            if isinstance(x, Node):
                txt = x.text().strip()
                after = flat[i + 1] if i + 1 < len(flat) and isinstance(flat[i + 1], str) else ""
                term = txt.rstrip("*")
                t = {"term": term, "new": txt.endswith("*") or after.lstrip().startswith("*")}
                expected = SPEC + term.replace(":", "-")
                if x.attrs.get("href") != expected:
                    t["href"] = x.attrs.get("href")
                terms.append(t)
        ds, os_, total, comment = (cells[i] if i < len(cells) else None for i in range(1, 5))
        row = {"terms": terms,
               "datasets": names(inline(ds)) if ds else [],
               "ontologies": names(inline(os_)) if os_ else []}
        if total is not None and plain(inline(total)) not in ("", "-"):
            row["total"] = plain(inline(total))
        if row["datasets"] == "-" and row["ontologies"] == "-":
            row = {"terms": terms, "abstract": True}
        c = plain(inline(comment)) if comment is not None else ""
        if c:
            row["comment"] = c
        modules[-1]["rows"].append(row)
    return modules


def template(page: str) -> str:
    """The page with each table replaced by a placeholder, and two placeholders for the new sections."""
    out = re.sub(r'<table class="numbered" id="([\w-]+)">.*?</table>',
                 lambda m: f"<!-- usage-report: table {m.group(1)} -->", page, flags=re.S)
    out = out.replace("      SSN in the 2023 update. </p>\n  </section>",
                      "      SSN in the 2023 update. </p>\n    <!-- usage-report: section contribute -->\n  </section>", 1)
    return out.replace('    <section id="usage">',
                       "    <!-- usage-report: section software -->\n"
                       "    <!-- usage-report: section standards -->\n"
                       '    <section id="usage">', 1)


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "usage" / "index.html"
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "usage" / "data" / "report.json"
    b = Builder()
    b.feed(src.read_text(encoding="utf-8"))
    data = {
        "about": "Hand-maintained data of the SOSA/SSN usage report. Edit this file, then run "
                 "ssn/scripts/usage_report.py to rebuild ssn/usage/index.html. Schema: ssn/usage/data/README.md.",
        "datasets": entries(b.root, "old-datasets", "2017", "dataset") + entries(b.root, "new-datasets", "2023", "dataset"),
        "ontologies": entries(b.root, "old-ontologies", "2017", "ontology") + entries(b.root, "new-ontologies", "2023", "ontology"),
        "standards": [],
        "term_usage": term_usage(b.root),
    }
    dst.parent.mkdir(parents=True, exist_ok=True)
    (src.parent / "template.html").write_text(template(src.read_text(encoding="utf-8")), encoding="utf-8")
    dst.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{dst}: {len(data['datasets'])} datasets, {len(data['ontologies'])} ontologies, "
          f"{sum(len(m['rows']) for m in data['term_usage'])} term rows in {len(data['term_usage'])} modules")


if __name__ == "__main__":
    main()
