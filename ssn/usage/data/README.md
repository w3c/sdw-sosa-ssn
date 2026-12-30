# Data of the usage report

`ssn/usage/index.html` is generated: do not edit it. Edit the files of this folder or
`ssn/usage/template.html` (the prose), then run

```sh
python3 ssn/scripts/usage_report.py           # rebuild ssn/usage/index.html
python3 ssn/scripts/usage_report.py --check   # list the inconsistencies of the data
```

The output is static HTML for ReSpec, with no custom CSS or script. The call for
contributions and the "Implementations wanted" notes are ReSpec editor's notes
(`class="ednote"`).

## Files

- `report.json`: maintained by hand. Its first version was extracted from the hand-written
  page (`ssn/scripts/usage_report_extract.py`) with nothing dropped: names are kept as
  written, even where they differ from an identifier (`--check` lists them).
- Any other `*.json` file: a generated contribution, with the same kinds of entries, for
  instance `software.json` produced by the
  [sosa-usage-oss](https://github.com/maximelefrancois86/sosa-usage-oss) project. Its
  entries carry the terms they use, and the generator adds them to the rows of the term
  usage. Entries with `"status": "draft"` are shown marked "(draft)", with an editor's note,
  until their maintainers confirm them; `--checked-only` leaves them out.

## Inline content

A cell that holds more than plain text is a list of: strings; `{"text": …, "href": …}` for a
link; `"\n"` for a line break.

## report.json

```jsonc
{
  "datasets": [            // lists "Datasets for 2017 edition" and "New datasets for 2023 edition"
    {"id": "D24", "edition": "2023",          // "2017" or "2023": which list
     "dataset": [{"text": "SAREF", "href": "https://saref.etsi.org/core/"}],   // inline
     "source": ["Maxime Lefrançois, ", {"text": "…", "href": "…"}],           // inline
     "label": ["SEAS-SSN", "\n", "Alignment"]}  // optional: identifier shown on two lines
  ],
  "ontologies": [          // same fields, with "ontology" in place of "dataset"
    {"id": "SAREF", "edition": "2023", "ontology": [{"text": "…", "href": "…"}], "source": []}
  ],
  "standards": [           // section "Standards", shown when not empty
    {"text": [ … inline … ], "status": "draft"}
  ],
  "term_usage": [          // section "Term usage", one subsection per module
    {"module": "SOSA Common",
     "rows": [
       {"terms": [{"term": "sosa:hasInput", "new": false},     // new: added in the 2023 edition (asterisk)
                  {"term": "sosa:inputFor", "new": true}],
        "datasets": ["D14", "D19"],                            // identifiers, as listed
        "ontologies": ["PEP-SSN Alignment", "FixO3"],
        "comment": "…",                                        // optional
        "total": "…"},                                         // optional; else computed
       {"terms": [{"term": "sosa:Execution", "new": true}],
        "abstract": true, "comment": "…"}                      // "-" in every evidence column
     ]}
  ]
}
```

Terms of the 2023 ontology files (`ssn/rdf/ontology/core`, `extensions`) that no row lists
get a row of their own in the page, with no evidence, so that they are visible and get a
call for implementations.

## Generated contributions (software.json and others)

```jsonc
{
  "generated_by": "sosa-usage-oss, scripts/export_report_data.py",
  "date": "2026-12-09",
  "software": [
    {"id": "connected-systems-pygeoapi",      // shown in the lists, and in the anchor #software-<id>; unique
     "name": "connected-systems-pygeoapi",
     "url": "https://github.com/52North/connected-systems-pygeoapi",
     "description": "…",
     "source": ["Jan Speckamp, 52°North Spatial Information Research GmbH"],   // inline
     "editors": false,                         // true: maintained by an editor or their organisation (asterisk)
     "last_use": "2025-10-24",                 // last commit on the files that use the terms
     "commit": "6ad75aa…",
     "terms": ["sosa:Sensor", "sosa:ObservingProcedure"],
     "evidence": ["https://github.com/…/blob/<commit>/<path>"],
     "status": "draft"}                        // "draft" until its maintainers confirm it
  ],
  "datasets": [ … same fields as in report.json, plus "terms", "status" … ],
  "ontologies": [ … ]
}
```

## Counting

A row of the term usage gets the evidence listed in `report.json` and the generated
entries that use one of its terms. Its total counts all of them; its *independent* evidence
leaves out the entries marked with an asterisk. A row with fewer than two independent pieces
of evidence gets an "Implementations wanted" note, and is listed in the call for
contributions.

## Layout

The page has no table: each entry, and each term (or pair of inverse properties) of the term usage,
is a `<div>` of a definition list, as in the term descriptions of the ontology, so that the page
reads well on a phone. Each generated entry has an anchor: `#dataset-<id>`, `#ontology-<id>`,
`#software-<id>`; each term, `#usage-<prefix>-<Term>`. The identifiers listed as evidence of a term
link to their entry.
