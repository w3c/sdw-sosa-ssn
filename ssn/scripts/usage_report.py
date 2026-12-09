#!/usr/bin/env python3
"""Build the SOSA/SSN usage report (ssn/usage/index.html) from structured data.

Inputs, in ssn/usage/:
- template.html: the prose of the report; each generated part is a placeholder comment
  `<!-- usage-report: table <id> -->` or `<!-- usage-report: section <name> -->`;
- data/report.json: the datasets, ontologies, standards and term usage, maintained by hand;
- data/*.json other than report.json: generated contributions (for instance software.json,
  produced by the sosa-usage-oss project), with the same kinds of entries plus `software`.
  Entries with `"status": "draft"` (not yet confirmed by their maintainers) are shown, marked
  "(draft)" with an editor's note, unless --checked-only is given.

The output is static HTML for ReSpec: no script fills the tables in the browser.

Usage:
  python3 ssn/scripts/usage_report.py                    # rebuild ssn/usage/index.html
  python3 ssn/scripts/usage_report.py --checked-only -o ssn/usage/checked.html
  python3 ssn/scripts/usage_report.py --check            # list inconsistencies, write nothing
Standard library only.
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USAGE = ROOT / "usage"
SPEC = "https://www.w3.org/TR/vocab-ssn-2023#dfn-"
MODULE_FILES = {  # module name in the report -> ontology file of the 2023 edition
    "SOSA Common": "core/sosa-common.ttl",
    "SOSA Actuation": "core/sosa-actuation.ttl",
    "SOSA Observation": "core/sosa-observation.ttl",
    "SOSA Sampling": "core/sosa-sampling.ttl",
    "SOSA OMS": "extensions/sosa-oms.ttl",
    "Sample relations": "extensions/sample-relations.ttl",
    "SOSA System": "extensions/sosa-system.ttl",
}
CAPTIONS = {
    "old-datasets": "Datasets for 2017 edition",
    "new-datasets": "New datasets for 2023 edition",
    "old-ontologies": "Ontologies that reuse the SSN ontology 2017 edition",
    "new-ontologies": "New ontologies for 2023 edition",
    "software-table": "Open-source software that uses SOSA/SSN terms",
    "term-usage": "Core Ontology term usage ",
}


# --------------------------------------------------------------------------- data

def load(data_dir: Path, checked_only: bool) -> dict:
    report = json.loads((data_dir / "report.json").read_text(encoding="utf-8"))
    data = {"datasets": report.get("datasets", []), "ontologies": report.get("ontologies", []),
            "standards": report.get("standards", []), "software": [],
            "term_usage": report["term_usage"], "contributions": []}
    for f in sorted(data_dir.glob("*.json")):
        if f.name == "report.json":
            continue
        extra = json.loads(f.read_text(encoding="utf-8"))
        data["contributions"].append({"file": f.name, **{k: extra.get(k) for k in ("generated_by", "date")}})
        for kind in ("datasets", "ontologies", "standards", "software"):
            for e in extra.get(kind, []):
                if e.get("status") == "draft" and checked_only:
                    continue
                data[kind].append({**e, "_from": f.name, "_draft": e.get("status") == "draft"})
    if checked_only:
        data["standards"] = [s for s in data["standards"] if s.get("status") != "draft"]
    return data


def aliases() -> dict:
    """Term -> the 2023 term whose row receives its evidence, read from the ontology files.

    A deprecated term with an equivalent (owl:equivalentClass, owl:equivalentProperty; for
    instance ssn:System -> sosa:System) counts for its equivalent; a deprecated class with no
    equivalent counts for its superclass (sosa:ObservableProperty -> sosa:Property), as the
    comment of the sosa:Property row already says.
    """
    out = {}
    for f in sorted((ROOT / "rdf" / "ontology").glob("*/*.ttl")):
        text = re.sub(r"^\s*#.*$", "", f.read_text(encoding="utf-8"), flags=re.M)  # comment lines
        for st in re.split(r"\s\.\s*\n", text):
            m = re.match(r"\s*((?:sosa|ssn|ssn-system):\w+)\s", st)
            if not m:
                continue
            eq = re.findall(r"owl:equivalent(?:Class|Property)\s+(sosa:\w+)", st)
            if eq:
                out[m.group(1)] = eq[0]
            elif "owl:deprecated true" in st:
                sup = re.findall(r"rdfs:subClassOf\s+(sosa:\w+)", st)
                if sup:
                    out[m.group(1)] = sup[0]
    return out


ALIASES = None


def canonical(term: str) -> str:
    global ALIASES
    if ALIASES is None:
        ALIASES = aliases()
    return ALIASES.get(term, term)


def evidence_by_term(entries: list) -> dict:
    """2023 term -> the generated entries that use it, or a deprecated term it replaces."""
    out = {}
    for e in entries:
        for t in e.get("terms", []):
            for key in {t, canonical(t)}:
                if e not in out.setdefault(key, []):
                    out[key].append(e)
    return out


# --------------------------------------------------------------------------- HTML

def esc(s: str) -> str:
    return html.escape(s, quote=False)


def inline(cell) -> str:
    if isinstance(cell, str):
        return esc(cell)
    out = []
    for x in cell:
        if x == "\n":
            out.append("<br>")
        elif isinstance(x, str):
            out.append(esc(x))
        else:
            out.append(f'<a href="{html.escape(x["href"])}">{esc(x["text"])}</a>')
    return "".join(out)


def star(e: dict) -> str:
    return "*" if e.get("editors") else ""


def entry_id(kind: str, e: dict) -> str:
    """The id of the row of a generated entry, for links from elsewhere (an issue, a review)."""
    return f"{kind}-" + re.sub(r"[^A-Za-z0-9_-]+", "-", e["id"]).strip("-")


def label(kind: str, e: dict) -> str:
    text = inline(e["label"]) if "label" in e else esc(e["id"])
    return text + star(e) + (" (draft)" if e.get("_draft") else "")


def drafts_note(entries: list) -> str:
    if not any(e.get("_draft") for e in entries):
        return ""
    return ("""<div class="ednote" title="Draft entries">
        Entries marked "(draft)" were found by a review of open-source repositories and are pending
        confirmation by their maintainers: their description and the names of their authors may change,
        and an entry is removed at its maintainers' request. Their evidence is already counted in
        <a href="#term-usage"></a>.
      </div>
      """)


def table(tid: str, headers: list, rows: list) -> str:
    """rows: a list of cells, a (row id, cells) pair, or a ready-made <tr> string."""
    head = "".join(f"\n            <th>{h}</th>" for h in headers)
    body = []
    for r in rows:
        if isinstance(r, str):
            body.append(r)
            continue
        rid, cells = r if isinstance(r, tuple) else (None, r)
        attr = f' id="{rid}"' if rid else ""
        body.append(f"\n          <tr{attr}>" + "".join(f"\n            <td>{c}</td>" for c in cells) + "\n          </tr>")
    return (f'<table class="numbered" id="{tid}">\n        <caption>{CAPTIONS[tid]}</caption>\n'
            f"        <thead>\n          <tr>{head}\n          </tr>\n        </thead>\n"
            f"        <tbody>{''.join(body)}\n        </tbody>\n      </table>")


def entry_table(tid: str, entries: list, kind: str, source: bool) -> str:
    rows = []
    for e in entries:
        main = inline(e.get(kind, []))
        if e.get("description"):
            main += f"<br>{esc(e['description'])}"
        r = [label(kind, e), main]
        if source:
            r.append(inline(e.get("source", [])))
        rows.append((entry_id(kind, e), r) if "_from" in e else r)
    headers = ["Identifier", kind.capitalize()] + (["Source"] if source else [])
    return drafts_note(entries) + table(tid, headers, rows)


def software_section(entries: list) -> str:
    if not entries:
        return ""
    rows = []
    for e in sorted(entries, key=lambda e: e["id"].lower()):
        main = f'<a href="{html.escape(e["url"])}">{esc(e["name"])}</a>'
        if e.get("description"):
            main += f"<br>{esc(e['description'])}"
        rows.append((entry_id("software", e),
                     [label("software", e), main, inline(e.get("source", [])), esc(e.get("last_use") or "")]))
    return f"""<section id="software">
      <h2>Software</h2>
      <p>
        <a href="#software-table"></a> presents open-source software that uses terms of the SSN ontology
        in its code, its data or its queries. The use of each term was found in the files of the repository,
        at the commit given in the data, and checked by hand. An asterisk marks software maintained by an
        editor of the ontology or by their organisation.
      </p>
      {drafts_note(entries)}{table("software-table", ["Identifier", "Software", "Source", "Last commit on the files that use the terms"], rows)}
    </section>
"""


def standards_section(entries: list) -> str:
    if not entries:
        return ""
    items = "".join(f"\n        <li>{inline(s['text'])}</li>" for s in entries)
    return f"""<section id="standards">
      <h2>Standards</h2>
      <p>The following standards build on SOSA/SSN terms.</p>
      <ul>{items}
      </ul>
    </section>
"""


def term_rows(data: dict) -> list:
    """The modules of the term usage table, each row with its evidence merged and counted.

    A row gets the evidence listed by hand in report.json, plus the generated entries (software,
    datasets, ontologies) that use one of its terms. Its independent evidence leaves out the
    entries of the editors (marked with an asterisk). Terms of the 2023 ontology files that no row
    lists get a row of their own, so that they appear in the table, with no evidence.
    """
    gen = {k: evidence_by_term([e for e in data[k] if "terms" in e]) for k in ("datasets", "ontologies", "software")}
    modules = [{"module": m["module"], "rows": [dict(r) for r in m["rows"]]} for m in data["term_usage"]]
    listed = {t["term"] for m in modules for r in m["rows"] for t in r["terms"]}
    for module, terms in ontology_terms().items():
        missing = [t for t in terms if t not in listed]
        if not missing:
            continue
        target = next((m for m in modules if m["module"] == module), None)
        if target is None:
            target = {"module": module, "rows": []}
            modules.append(target)
        target["rows"] += [{"terms": [{"term": t, "new": True}], "datasets": [], "ontologies": [], "auto": True}
                           for t in missing]
    seen = {}
    for m in modules:
        for r in m["rows"]:
            rid = "usage-" + r["terms"][0]["term"].replace(":", "-")
            seen[rid] = seen.get(rid, 0) + 1
            r["id"] = rid if seen[rid] == 1 else f"{rid}-{seen[rid]}"  # a row listed twice keeps a unique id
            if r.get("abstract"):
                continue
            terms = [t["term"] for t in r["terms"]]

            def merge(names, found):
                names = list(names)
                for t in terms:
                    for e in found.get(t, []):
                        n = e["id"] + star(e)
                        if n not in names:
                            names.append(n)
                return names
            r["datasets"] = merge(r.get("datasets", []), gen["datasets"])
            r["ontologies"] = merge(r.get("ontologies", []), gen["ontologies"])
            r["software"] = merge([], gen["software"])
            evidence = r["datasets"] + r["ontologies"] + r["software"]
            r["independent"] = len([n for n in evidence if not n.endswith("*")])
            r["wanted"] = r["independent"] < 2
    return modules


def row_id(r: dict) -> str:
    return r["id"]


def wanted_note(r: dict) -> str:
    have = "No independent evidence of use so far." if r["independent"] == 0 else "One independent evidence of use so far."
    return (f'<div class="ednote" title="Implementations wanted">{have} '
            f'<a href="#contribute">Report an implementation</a>.</div>')


def term_table(data: dict, modules: list) -> str:
    with_sw = bool(data["software"])
    headers = ["Term", "Datasets", "Ontologies"] + (["Software"] if with_sw else []) + ["Total", "Comment"]
    rows = []
    for m in modules:
        rows.append(f'\n          <tr>\n            <th colspan="{len(headers)}">Module: {esc(m["module"])}</th>\n          </tr>')
        for r in m["rows"]:
            cell = "\n              " + "\n              <br>\n              ".join(
                f'<a href="{html.escape(t.get("href") or SPEC + t["term"].replace(":", "-"))}">{esc(t["term"])}</a>'
                + ("*" if t.get("new") else "") for t in r["terms"]) + "\n            "
            comment = esc(r.get("comment", ""))
            if r.get("abstract"):
                rows.append((row_id(r), [cell, "-", "-"] + (["-"] if with_sw else []) + ["-", comment]))
                continue
            evidence = r["datasets"] + r["ontologies"] + r["software"]
            total = r.get("total") or (str(len(evidence)) if evidence else "")
            if r["wanted"]:
                comment = (comment + "\n              " if comment else "") + wanted_note(r)
            rows.append((row_id(r), [cell, esc(", ".join(r["datasets"])), esc(", ".join(r["ontologies"]))]
                         + ([esc(", ".join(r["software"]))] if with_sw else []) + [esc(total), comment]))
    return table("term-usage", headers, rows)


def contribute_section(modules: list) -> str:
    wanted = [r for m in modules for r in m["rows"] if r.get("wanted")]
    items = "".join(
        f'\n          <li>{esc(m["module"])}: ' + ", ".join(
            f'<a href="#{row_id(r)}">{esc(" / ".join(t["term"] for t in r["terms"]))}</a>'
            for r in m["rows"] if r.get("wanted")) + "</li>"
        for m in modules if any(r.get("wanted") for r in m["rows"]))
    return f"""<div class="ednote" id="contribute" title="Call for contributions">
      <p>
        The editors collect evidence of the use of SOSA/SSN terms in datasets, ontologies and open-source software.
        If you publish such an artefact, or know of one, please
        <a href="https://github.com/w3c/sdw-sosa-ssn/issues/new">open an issue</a> with a link to it
        (a permalink to the files at a given commit, for code) and the terms it uses,
        or propose the entry directly in <code>ssn/usage/data/report.json</code>.
      </p>
      <p>
        {len(wanted)} rows of <a href="#term-usage"></a> have fewer than two independent pieces of evidence.
        Implementations of these terms are especially welcome:
      </p>
      <ul>{items}
      </ul>
    </div>
"""


def build(data: dict, template: str) -> str:
    modules = term_rows(data)
    parts = {
        ("table", "old-datasets"): entry_table("old-datasets", [e for e in data["datasets"] if e.get("edition") == "2017"], "dataset", True),
        ("table", "new-datasets"): entry_table("new-datasets", [e for e in data["datasets"] if e.get("edition") != "2017"], "dataset", True),
        ("table", "old-ontologies"): entry_table("old-ontologies", [e for e in data["ontologies"] if e.get("edition") == "2017"], "ontology", False),
        ("table", "new-ontologies"): entry_table("new-ontologies", [e for e in data["ontologies"] if e.get("edition") != "2017"], "ontology", True),
        ("table", "term-usage"): term_table(data, modules),
        ("section", "contribute"): contribute_section(modules),
        ("section", "software"): software_section(data["software"]),
        ("section", "standards"): standards_section(data["standards"]),
    }
    used = set()

    def sub(m):
        key = (m.group(1), m.group(2))
        if key not in parts:
            sys.exit(f"unknown placeholder {m.group(0)}")
        used.add(key)
        return parts[key]
    out = re.sub(r"<!-- usage-report: (table|section) ([\w-]+) -->", sub, template)
    missing = set(parts) - used
    if missing:
        sys.exit(f"placeholders missing from the template: {sorted(missing)}")
    note = ("<!-- Generated by ssn/scripts/usage_report.py from ssn/usage/template.html and ssn/usage/data/*.json."
            " Do not edit: edit the data or the template, then rebuild. -->\n")
    return out.replace("<head>", note + "<head>", 1) if note not in out else out


# --------------------------------------------------------------------------- checks

def ontology_terms() -> dict:
    """module -> prefixed names declared at the start of a line in its 2023 file."""
    out = {}
    for module, f in MODULE_FILES.items():
        p = ROOT / "rdf" / "ontology" / f
        if p.exists():
            out[module] = sorted(set(re.findall(r"^((?:sosa|ssn|ssn-system):\w+)\s", p.read_text(encoding="utf-8"), re.M)))
    return out


def check(data: dict) -> list:
    issues = []
    ds_ids = {e["id"] for e in data["datasets"]}
    onto_ids = {e["id"] for e in data["ontologies"]}
    for kind, entries in (("dataset", data["datasets"]), ("ontology", data["ontologies"]), ("software", data["software"])):
        seen = set()
        for e in entries:
            if e["id"] in seen:
                issues.append(f"{kind} identifier used twice: {e['id']}")
            seen.add(e["id"])
            for x in e.get(kind, []) + e.get("source", []):
                if isinstance(x, dict) and not x["href"].strip():
                    issues.append(f"{kind} {e['id']}: empty link for '{x['text']}'")
    rows_of = {}
    unknown = {}  # (kind, name) -> rows where the name is listed
    for m in data["term_usage"]:
        for r in m["rows"]:
            key = tuple(t["term"] for t in r["terms"])
            if key in rows_of:
                issues.append(f"term row listed twice: {', '.join(key)} (modules {rows_of[key]} and {m['module']})")
            rows_of[key] = m["module"]
            if r.get("abstract"):
                continue
            for kind, field, ids in (("dataset", "datasets", ds_ids), ("ontology", "ontologies", onto_ids)):
                for n in r.get(field, []):
                    if n not in ids:
                        unknown.setdefault((kind, n), []).append(key[0])
    for (kind, n), rows in sorted(unknown.items()):
        issues.append(f"{kind} '{n}', listed in {len(rows)} term rows ({', '.join(rows[:3])}{', …' if len(rows) > 3 else ''}), "
                      f"is no identifier of the {kind} tables")
    in_table = {t for k in rows_of for t in k}
    for module, terms in ontology_terms().items():
        missing = [t for t in terms if t not in in_table]
        if missing:
            issues.append(f"{module}: {len(missing)} terms of the 2023 file have no row in report.json "
                          f"(a row is added to the page, with no evidence): {', '.join(missing)}")
    in_page = {t["term"] for m in term_rows(data) for r in m["rows"] for t in r["terms"]}
    for e in data["software"] + [e for e in data["datasets"] + data["ontologies"] if "terms" in e]:
        lost = [t for t in e.get("terms", []) if t not in in_page and canonical(t) not in in_page]
        if lost:
            issues.append(f"{e['id']} ({e.get('_from')}): terms with no row in the term usage table, "
                          f"and no 2023 equivalent (left out of the counts): {', '.join(lost)}")
    return issues


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=USAGE / "data")
    ap.add_argument("--template", type=Path, default=USAGE / "template.html")
    ap.add_argument("-o", "--output", type=Path, default=USAGE / "index.html")
    ap.add_argument("--checked-only", action="store_true", help="leave out the entries with status draft")
    ap.add_argument("--check", action="store_true", help="list inconsistencies of the data and write nothing")
    args = ap.parse_args()
    data = load(args.data, args.checked_only)
    if args.check:
        issues = check(data)
        print("\n".join(f"- {i}" for i in issues) or "no issue")
        return
    args.output.write_text(build(data, args.template.read_text(encoding="utf-8")), encoding="utf-8")
    print(f"{args.output}: {len(data['datasets'])} datasets, {len(data['ontologies'])} ontologies, "
          f"{len(data['software'])} software, {len(data['standards'])} standards")


if __name__ == "__main__":
    main()
