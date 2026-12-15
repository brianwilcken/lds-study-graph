"""Build a single positive projection shared by preview, document formats and retained receipts."""
from hashlib import sha256
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from scraper.study_ui import audit, notebook
from scraper.study_ui.provenance import registry, policy, verify
from scraper.study_ui.publication import citations, sources
from scraper.study_ui.publication.sources import require

SECTIONS = {
    "title": "Research title", "question": "Research question", "abstract": "Abstract",
    "method": "Methodology", "findings": "Synthesis findings", "commentary": "Commentary",
    "interpretations": "Interpretations", "questions": "Open questions", "notes": "Researcher notes",
    "quotes": "Quotations", "figures": "Graph illustrations", "citations": "Citation notes",
    "bibliography": "Bibliography", "audit": "Evidence audit", "models": "Model history",
}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Figure(Input):
    nodes: list[str] = Field(min_length=1, max_length=16)
    edges: list[str] = Field(min_length=1, max_length=8)


class Pick(Input):
    key: str = Field(pattern=r"^(branch:([a-f0-9]{32})?|(synthesis|assessment):[a-f0-9]{32})$")
    version_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    passages: list[str] = Field(max_length=5000)
    figures: list[Figure] = Field(default_factory=list, max_length=12)


class Selection(Input):
    selections: list[Pick] = Field(min_length=1, max_length=48)
    sections: list[str] = Field(min_length=1, max_length=len(SECTIONS))
    title: str = Field(default="", max_length=240)
    notes: list[str] = Field(default_factory=list, max_length=100)


class Download(Selection):
    fingerprint: str
    format: Literal["docx", "pdf", "zip", "bib", "svg", "png"]
    figure: int | None = Field(None, ge=1)


def prepare(db, sid, user, data):
    tree, active = sources.scope(db, sid, user)
    require(len(set(data.sections)) == len(data.sections) and set(data.sections) <= SECTIONS.keys(),
            "Choose each available section once.")
    require(len({s.version_id for s in data.selections}) == len(data.selections), "Choose each version once.")
    require(bool(data.notes) == ("notes" in data.sections), "Explicitly select the private notes to publish.")
    require(bool(any(p.figures for p in data.selections)) == ("figures" in data.sections),
            "Choose illustrations and their supporting evidence together.")
    notes = notebook.selected_notes(db, sid, user, data.notes)
    roster = registry.release()
    records = roster["statements"] if verify.enabled(roster) else []
    items, warnings, versions = [], [], []
    for i, pick in enumerate(data.selections, 1):
        item = sources.load(db, sid, user, pick, tree, active)
        require(len(pick.passages) == len(set(pick.passages)) and set(pick.passages) <= item["passages"].keys(),
                "Choose included passages from the selected version.")
        item["passages"] = {pid: item["passages"][pid] for pid in pick.passages}
        item["figures"] = pick.figures
        item["label"] = f'{i}. {item["kind"].capitalize()} · ' + ", ".join(item["authors"])
        versions.append({k: item[k] for k in ("key", "version_id", "authors")})
        items.append(item)
        warnings.extend(item["warnings"])
        if sources.correction_ids(db, item["passages"], user):
            warnings.append(f'Item {i} has a transcription correction. This selection uses the saved wording.')
        for p in item["passages"].values():
            if not p["available"]:
                warnings.append(f'Item {i} includes a retained quotation. Original access is unavailable. '
                                'Only the saved text and citation can be used.')
        if not pick.passages and set(data.sections) & {"quotes", "citations", "bibliography", "audit"}:
            warnings.append(f"Item {i} has no selected evidence.")
    works, mapping, retained, illustrations = {}, [], [], []
    private = {v["version_id"]: " ".join(v["text"].split()).casefold()
               for n in notebook.notes(db, sid, user["username"], tree)
               for v in n["versions"] if v["version_id"] not in data.notes}
    blocks = {section: [] for section in data.sections}

    def cite(item, pid):
        p = item["passages"][pid]
        reviewed = next((r for r in records if policy.extract(r, p)), None)
        if reviewed and reviewed.get("person"):
            reviewed = dict(reviewed, byline=roster["people"][reviewed["person"]][0])
        work, ref = citations.describe(p, p.get("accessed") or item["acquired"], reviewed)
        key = work["key"]
        first = key not in works
        works.setdefault(key, work)
        number = len(mapping) + 1
        ref.update(number=number, first=first, note=citations.note(work, ref, first),
                   version=item["version_id"], passage=pid)
        mapping.append(ref)
        if ref["missing"]:
            warnings.append(f'Incomplete reference · {work["title"]} · missing ' + ", ".join(ref["missing"]))
        src = p["source"]
        retained.append(dict(number=number, title=p["title"], quote=p["quote"], collection=p["collection"],
                             chunk=src.get("chunk_id"), revision=src.get("source_revision"),
                             start=src.get("start"), end=src.get("end"),
                             sha256=sha256(p["quote"].encode()).hexdigest()))
        return number

    def append(section, role, text, item=None, ids=(), **extra):
        blocks[section].append(dict(role=role, text=text, heading=item["label"] if item else "",
                                    citations=[cite(item, pid) for pid in ids], **extra))

    # Citation numbers follow the reading order. Back matter is finalized after all occurrences.
    for section in data.sections:
        if section == "title":
            append(section, "Title", data.title.strip() or items[0]["question"])
        elif section == "notes":
            for n in notes:
                append(section, "Researcher · " + n["author"], n["text"])
        elif section in ("citations", "bibliography", "audit"):
            continue
        else:
            for item in items:
                passages = item["passages"]
                if section == "question":
                    append(section, "Research question", item["question"], item)
                elif section == "method":
                    append(section, "Research method", item["method"] + f" Selected excerpts · {len(passages)}", item)
                elif section == "models" and item["model"]:
                    text = f'{item["model"]} · {item["created"]}'
                    for stat in item["stats"]:
                        text += "\n" + " · ".join(f"{k.replace('_', ' ')} {v}" for k, v in stat.items())
                    append(section, "Inference record", text, item)
                elif section == "quotes":
                    for pid, passage in passages.items():
                        append(section, "Quotation · " + passage["title"], passage["quote"], item, [pid])
                elif section == "figures":
                    for selection in item["figures"]:
                        graph = item["graph"]
                        nodes = {n["id"]: n["label"] for n in graph["nodes"]}
                        edges = {e["id"]: e for e in graph["edges"]}
                        require(len(set(selection.edges)) == len(selection.edges) and set(selection.edges) <= edges.keys(),
                                "An illustrated relationship is unavailable. Reopen the selection.")
                        chosen = [edges[e] for e in selection.edges]
                        ends = {e[k] for e in chosen for k in ("source", "target")}
                        require(ends == set(selection.nodes), "Choose exactly the endpoints of the selected arrows.")
                        lines, numbers = [], []
                        for edge in chosen:
                            require(set(edge["evidence"]) <= passages.keys(),
                                    "Include every excerpt supporting the selected relationships.")
                            refs = [cite(item, pid) for pid in edge["evidence"]]
                            numbers.extend(refs)
                            lines.append(dict(source=nodes[edge["source"]], target=nodes[edge["target"]],
                                              label=edge["label"], references=refs))
                        illustrations.append(lines)
                        n = len(illustrations)
                        caption = f"Figure {n}"
                        if "citations" not in blocks:
                            caption += "".join(f' · [{num}] {mapping[num-1]["locator"]}' for num in numbers)
                        append(section, "Illustration", caption, item, figure=n)
                        blocks[section][-1]["citations"] = numbers
                else:
                    for paragraph in item["paragraphs"]:
                        if section != "abstract" and sources.classify(item["kind"], paragraph) != section:
                            continue
                        ids = paragraph.get("citations", [])
                        if not ids or not set(ids) <= passages.keys():
                            warnings.append(f'{item["label"]} · {SECTIONS[section]} omitted text that depends on '
                                            'excluded or missing evidence.')
                            continue
                        normalized = " ".join(paragraph["text"].split()).casefold()
                        if any(private.get(key) and private[key] in normalized for key in item["note_inputs"]):
                            warnings.append("A paragraph reproduces an unselected private note and was withheld.")
                            continue
                        role = "Generated analysis" if item["model"] else "Policy comparison"
                        if section == "abstract":
                            role += " · opening extract"
                        elif paragraph.get("finding"):
                            role += " · " + paragraph["finding"]
                        append(section, role, paragraph["text"], item, ids)
                        if section == "abstract":
                            break

    # A stand-alone reference list, evidence register or BibTeX export can start with excerpts alone.
    if not mapping and set(data.sections) & {"citations", "bibliography", "audit"}:
        for item in items:
            for pid in item["passages"]:
                cite(item, pid)
    if "citations" in blocks:
        for ref in mapping:
            append("citations", "Citation " + str(ref["number"]), ref["note"], url=ref["url"])
    if "bibliography" in blocks:
        for w in citations.ordered(works.values()):
            append("bibliography", "Reference", citations.bibliography(w), url=w["url"])
    evidence = []
    if "audit" in blocks:
        decisions = {item["version_id"]: item["decisions"] for item in items}
        for ref, saved in zip(mapping, retained):
            record = {k: v for k, v in saved.items() if k != "quote" and v is not None}
            record.update(version=ref["version"], locator=ref["locator"], key=ref["key"])
            record.update({k: v for k, v in decisions[ref["version"]].get(ref["passage"], {}).items()
                           if v is not None})
            evidence.append(record)
            append("audit", "Evidence " + str(ref["number"]),
                   "\n".join(f"{k} · {v}" for k, v in record.items() if k != "number"))
    if mapping and "citations" not in blocks:
        warnings.append("Citation notes are off. Individual source locators will not appear as footnotes.")
    for key, rows in blocks.items():
        if not rows:
            warnings.append(f"{SECTIONS[key]} has no available content and will be omitted.")
    sections = [dict(key=k, title=SECTIONS[k], blocks=v) for k, v in blocks.items() if v]
    if not sections:
        raise HTTPException(422, "No publishable content remains. Select supporting evidence or another section.")
    result = dict(style=citations.STYLE, versions=versions, notes=data.notes, sections=sections,
                  figures=illustrations, citations=mapping, works=citations.ordered(works.values()),
                  warnings=list(dict.fromkeys(warnings)), audit=evidence)
    result["fingerprint"] = audit.version([data.model_dump(include=set(Selection.model_fields)), result, retained])
    return result, retained
