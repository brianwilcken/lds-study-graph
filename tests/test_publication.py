"""D067–D075. Exercise saved versions through the authenticated publication routes."""
from io import BytesIO
import json
from zipfile import ZipFile

import bibtexparser
from lxml import etree as ET
from PIL import Image
import pypdfium2

from scraper.study_ui import auth, corrections, research, retrieval
from scraper.study_ui.publication import formats, word
from test_delve_graph import study, HEADERS, login, entity, relation
from test_peer import send, fork, pick, switch, compare, peer
from test_synthesis import choices, run, calls, dispose, pin
from test_evidence_review import edit

PATH = "/publication"
FIGURE = {"nodes": ["entity-one", "entity-two", "entity-pupil"], "edges": ["relationship-one", "relationship-two"]}
SECTIONS = ["title", "question", "method", "quotes", "figures", "citations", "bibliography"]


def choose(version, ids=("first", "second"), sections=SECTIONS):
    selection = {"key": "branch:", "version_id": version, "passages": list(ids)}
    if "figures" in sections:
        selection["figures"] = [FIGURE]
    return {"selections": [selection], "title": "Research on teaching", "sections": sections}


def preview(study, data, code=200):
    return study.post(PATH + "/preview", data, code)


def download(study, data, plan, kind, status=200, **extra):
    r = study.client.post(study.base + PATH + "/download", headers=HEADERS, json=data |
                          {"format": kind, "fingerprint": plan["fingerprint"], **extra})
    assert r.status_code == status, r.text[:500]
    return r


def receipt(study, response):
    return study.get(PATH + "?record=" + response.headers["X-Publication-ID"])


def publication(study):
    items = []
    for i, (page, edition) in enumerate([(20, "1843"), (21, "1843"), (20, "1940"), (77, "OMITTED")]):
        key = str(i)
        p = study.first | dict(id=key, chunk_id=key, document_id=edition, kind="book", collection="journal-of-discourses",
            text="OMITTED_SECRET" if i == 3 else f"Teaching {i} on law. “Liberté & faith.” " * 24,
            url=f"https://example.org/book/{edition}?p={page}&lang=en", title="The Law & the Saints",
            speaker="Zoë Núñez", edition=edition, date="1843-02-28", publisher="Press #1 & Co.", volume=1,
            page_start=page, page_end=page, end=None)
        items.append(retrieval._passage(key, p, "search"))
    graph = retrieval.EvidenceGraph({"passages": items}, ["journal-of-discourses"])
    teacher, law, truth = entity("one", "John Taylor"), entity("pupil", "Law & order"), entity("two", "Intelligence")
    for edge, left, right, pid in [("one", teacher, law, "0"), ("two", truth, law, "1"),
                                    ("excluded", law, entity("secret", "UNSELECTED_LABEL"), "2")]:
        graph.connect(relation(edge, left, right, None), {pid: graph.passages[pid]})
    root = research.begin("reader", "What does law mean?",
                          {"model": "gemma4:12b", "collections": ["journal-of-discourses"], "effort": "low"})
    root.checkpoint(result=graph.snapshot(), status="complete")
    study.base = "/api/research/" + root.session_id
    data = choose(root.revision_id, ["0", "1", "2"])
    note = study.post("/notebook/note", {"text": "My own argument.", "target": {"revision_id": root.revision_id, "kind": "branch"}})
    study.post("/notebook/note", {"previous_id": note["version_id"], "text": "PRIVATE_NOTE"})
    return data | {"notes": [note["version_id"]], "sections": SECTIONS + ["notes", "audit"]}


def test_selection_graph_and_native_word(study, tmp_path):
    data = publication(study)
    plan = preview(study, data)
    assert [s["key"] for s in plan["sections"]] == data["sections"]
    assert len(plan["works"]) == 2
    a, b, c = plan["citations"][:3]
    assert a["first"] and not b["first"] and c["first"]
    assert "Núñez" in b["note"] and "Zoë" not in b["note"] and "21" in b["note"]
    assert "20" in a["locator"] and a["key"] == b["key"] != c["key"]
    assert "PRIVATE_NOTE" not in json.dumps(plan)
    assert "UNSELECTED_LABEL" not in json.dumps(plan)
    preview(study, data | {"notes": []}, 409)
    preview(study, data | {"selections": [data["selections"][0] | {"passages": ["0"]}]}, 409)
    svg = download(study, data, plan, "svg", figure=1)
    assert svg.text == plan["images"][0] and "Intelligence" in svg.text and "UNSELECTED_LABEL" not in svg.text
    assert not ET.fromstring(svg.content).xpath("//*[local-name()='metadata']")
    assert len(receipt(study, svg)["retained"]) == 2
    png = download(study, data, plan, "png", figure=1)
    assert Image.open(BytesIO(png.content)).width >= 2400
    doc = download(study, data, plan, "docx")
    assert doc.content.startswith(b"PK")
    with ZipFile(BytesIO(doc.content)) as archive:
        for name in archive.namelist():
            for token in (b"OMITTED_SECRET", b"UNSELECTED_LABEL", b"PRIVATE_NOTE"):
                assert token not in archive.read(name)
        assert archive.read("word/media/figure-1.png") == png.content
        xml = ET.fromstring(archive.read("word/document.xml"))
        foot = ET.fromstring(archive.read("word/footnotes.xml"))
        assert len(xml.findall(".//w:footnoteReference", word.NS)) == len(foot.findall(".//w:footnoteRef", word.NS)) == 5
        assert "TOC" in xml.find(".//w:instrText", word.NS).text
        assert b"Heading2" in archive.read("word/document.xml")
        assert b"https://example.org" in archive.read("word/_rels/footnotes.xml.rels")
        assert "My own argument." in "".join(xml.itertext())
    assert receipt(study, doc)["publication"]["style"] == plan["style"]
    (tmp_path / "test.docx").write_bytes(doc.content)


def test_pdf_bibtex_and_offline_archive(study, tmp_path):
    data = publication(study)
    plan = preview(study, data)
    pdf = download(study, data, plan, "pdf")
    with pypdfium2.PdfDocument(pdf.content) as doc:
        assert len(doc) > 1
        text = " ".join(p.get_textpage().get_text_range() for p in doc)
        assert "Núñez" in text and "Liberté" in text and "My own argument" in text and "Citation 5" in text
        assert "OMITTED_SECRET" not in text and "PRIVATE_NOTE" not in text
    bib = download(study, data, plan, "bib").content
    refs = bibtexparser.loads(bib.decode()).entries
    assert len({r["ID"] for r in refs}) == 2 and {r["edition"] for r in refs} == {"1843", "1940"}
    assert "Núñez" in refs[0]["author"] and "PRIVATE" not in bib.decode()
    for include in (True, False):
        if not include:
            data["sections"].remove("audit")
        plan = preview(study, data)
        raw = download(study, data, plan, "zip").content
        folder = tmp_path / str(include)
        with ZipFile(BytesIO(raw)) as archive:
            assert ("audit.json" in archive.namelist()) == include
            for name in archive.namelist():
                assert not any(k in archive.read(name) for k in (b"PRIVATE_NOTE", b"OMITTED_SECRET", b"UNSELECTED_LABEL"))
            archive.extractall(folder)
        folder = folder.rename(tmp_path / ("moved" + str(include)))
        markdown = (folder / "manuscript.md").read_text()
        assert ("audit.json" in markdown) == include
        assert (folder / "references.bib").read_bytes() == bib
        for f in ("figures/figure-1.svg", "figures/figure-1.png", "references.bib"):
            assert "(" + f + ")" in markdown and (folder / f).is_file()


def test_selection_access_and_atomic_failure(study, monkeypatch):
    data = choose(study.root)
    plan = preview(study, data)
    assert study.get(PATH)["items"][0]["current"] == study.root
    bad = data | {"title": "Different title"}
    download(study, bad, plan, "pdf", 409)
    download(study, data, plan, "png", 409, figure=2)
    monkeypatch.setattr(formats, "pdf", lambda *_: (_ for _ in ()).throw(ValueError("failure")))
    download(study, data, plan, "pdf", 503)
    assert not study.get(PATH)["history"] and study.get("/evidence")["revision_id"] == study.root
    doc = download(study, data, plan, "docx")
    record = receipt(study, doc)
    login(study.client, "admin")
    assert study.client.get(study.base + PATH + "?record=" + record["id"]).status_code == 404
    preview(study, data, 404)


def test_exact_versions_and_excluded_commentary(study, calls):
    note = study.post("/notebook/note", {"target": {"revision_id": study.root, "kind": "branch"}, "text": "PERSONAL"})
    revised = edit(study, {"revision_id": study.root}, "revise", model="gemma4:12b", note_versions=[note["version_id"]])
    data = choose(revised["revision_id"], ("second",), ["question", "commentary", "quotes", "citations", "models"])
    result = preview(study, data)
    assert "PERSONAL" not in json.dumps(result) and "Teach with patience" not in json.dumps(result)
    assert any("excluded" in w for w in result["warnings"])
    data["selections"][0]["passages"].append("first")
    plan = preview(study, data)
    assert "PERSONAL" not in json.dumps(plan)
    assert any("Private notes" in w for w in plan["warnings"])
    assert any(s["key"] == "commentary" for s in plan["sections"])


def test_taylor_reviewed_contribution_and_correction(study, calls, monkeypatch):
    """A controlled Taylor investigation with fictional transcript text and a reviewed branch."""
    from scraper.study_ui import locations
    from test_evidence_review import read

    data = publication(study)
    original = study.base
    first = data["selections"][0]
    first.pop("figures")
    share, _ = send(study, first | {"passages": ["0", "1"]}, recipient="admin")
    login(study.client, "admin")
    child, = fork(study, share["version_id"])
    revised = edit(study, child, "revise", model="gemma4:12b")
    proposal, _ = send(study, pick(child | revised), contribute=True)
    switch(study, "reader", original)
    _, review = compare(study, proposal["version_id"])
    peer(study, "/apply", review | {"choices": {pick(child)["key"]: "copy"}})
    accepted, = study.get("/branches")["branches"]
    pin(study, accepted, "1")
    saved = run(study, choices(accepted))
    selected = {"key": "synthesis:" + saved["series_id"], "version_id": saved["version_id"], "passages": ["1", "2"]}
    data = {"selections": [first | {"passages": ["0"], "figures": []}, pick(accepted) | {"passages": ["1"]}, selected],
            "sections": ["findings", "quotes", "citations", "bibliography", "audit"]}
    plan = preview(study, data)
    assert any("admin" in v["authors"] for v in plan["versions"])
    assert plan["citations"][0]["first"] and not plan["citations"][1]["first"]
    single = preview(study, data | {"selections": [data["selections"][1]]})
    assert single["citations"][0]["first"] and "21" in single["citations"][0]["note"]
    response = download(study, data, plan, "zip")
    historical = receipt(study, response)
    assert "Teaching 0" in historical["retained"][0]["quote"]
    old = study.get("/evidence")["result"]["passages"][0]
    new = old["source"] | dict(kind="book", collection=old["collection"], chunk_id="corrected", text="Revised reading.",
                                source_revision="B", end=16)
    monkeypatch.setattr(locations, "_point", lambda _: new)
    with auth.connection() as db:
        corrections.publish(db, corrections.Mapping(collection=old["collection"], old_revision="A", new_revision="B",
            old={"chunk_id": "0", "start": 0, "end": len(old["quote"])}, edition="Correction",
            replacements=[{"chunk_id": "corrected"}]))
    assert any("correction" in x for x in preview(study, data)["warnings"])
    download(study, data, plan, "docx", 409)
    notice = read(study)["corrections"][0]["id"]
    compared = study.get("/review/correction?correction_id=" + notice)
    edit(study, {"revision_id": first["version_id"]}, "correction", accept=True,
         correction_id=notice, fingerprint=compared["fingerprint"])
    dispose(study, accepted)
    preview(study, data, 409)
    assert receipt(study, response) == historical
    assert historical["retained"][0]["revision"] == "A" and "Revised reading" not in str(historical)


def test_revoked_grant_rechecked_before_and_during_download(study, monkeypatch):
    with auth.connection() as db:
        db.execute("""INSERT INTO library_documents(id,owner,name,kind,title,sha256,created_at)
                      VALUES('A','reader','text','file','Test','A','today')""")
        db.execute("INSERT INTO document_grants VALUES ('grant','A','reader','admin','today',NULL)")
    doc = study.first | {"document_id": "A", "collection": "personal", "url": "https://example.test/SECRET"}
    original = research.begin("reader", "Why?", {"documents": {"A": {"revision": "A"}}, "collections": []})
    p = retrieval._passage("first", doc, "search", {"A": "Historical paper"})
    original.checkpoint(result={"passages": [p | {"cache": "SECRET"}], "graph": {"nodes": [], "edges": []}},
                        status="complete")
    study.base = "/api/research/" + original.session_id
    share, _ = send(study, {"key": "branch:", "version_id": original.revision_id}, recipient="admin")
    login(study.client, "admin")
    child, = fork(study, share["version_id"])
    data = {"selections": [pick(child) | {"passages": ["first"]}], "sections": ["quotes", "citations", "bibliography"]}
    plan = preview(study, data)
    assert plan["citations"][0]["available"]
    old = download(study, data, plan, "docx")
    saved = receipt(study, old)
    render = formats.render

    def revoke(*args):
        with auth.connection() as db:
            db.execute("UPDATE document_grants SET revoked_at='now'")
        return render(*args)

    monkeypatch.setattr(formats, "render", revoke)
    download(study, data, plan, "zip", 409)
    monkeypatch.setattr(formats, "render", render)
    assert len(study.get(PATH)["history"]) == 1
    assert receipt(study, old) == saved
    fresh = preview(study, data)
    assert not fresh["citations"][0]["available"] and "SECRET" not in json.dumps(fresh)
    assert any("retained quotation" in w for w in fresh["warnings"])
    for kind in ("docx", "pdf", "zip", "bib"):
        record = receipt(study, download(study, data, fresh, kind))
        assert record["retained"][0]["quote"] == doc["text"]
        assert "SECRET" not in json.dumps(record) and "/api/library" not in json.dumps(record)
    with auth.connection() as db:
        db.execute("DELETE FROM library_documents WHERE id='A'")
    assert receipt(study, old) == saved
    assert not preview(study, data)["citations"][0]["available"]


def test_assessment_partial_and_standalone_choices(study):
    record = study.post("/authority", {"revision": study.root, "mode": "trace"})
    choice = next(v for v in study.get(PATH)["items"] if v["key"] == "assessment:" + record["id"])
    data = {"selections": [{"key": choice["key"], "version_id": choice["current"], "passages": ["1"]}],
            "sections": ["method", "quotes", "citations", "audit"]}
    view = preview(study, data)
    assert "Registry" in str(view) and view["audit"][0]["determination"] == "canonical wording"
    assert any("scripture reference" in w for w in view["warnings"]) and "Teach with faith" not in json.dumps(view)
    no_notes = choose(study.root, sections=["figures"])
    plan = preview(study, no_notes)
    assert "[1]" in plan["sections"][0]["blocks"][0]["text"]
    with ZipFile(BytesIO(download(study, no_notes, plan, "docx").content)) as z:
        assert b"footnoteReference" not in z.read("word/document.xml")
    # A researcher can request just the citation manager file without publishing quotations.
    bibliography = choose(study.root, sections=["bibliography"])
    plan = preview(study, bibliography)
    assert b"Teach with" not in download(study, bibliography, plan, "bib").content


def test_citation_variants_and_late_insertion(study):
    from scraper.study_ui.publication import citations
    raw = study.first | {"title": "An early address", "collection": "general-conference", "kind": "conference_talk",
                         "talk_id": "address", "speaker": "Jane Doe", "conference": "1852/08",
                         "paragraph": 2, "time_start": 0, "time_end": 15, "url": "https://example.org/source"}
    passage = retrieval._passage("p", raw, "search") | {"available": True}
    passage["source"].update(reference=None, publisher=None)
    work, ref = citations.describe(passage, "2026-12-15")
    assert "August 1852" in citations.note(work, ref, True)
    assert ref["locator"] == "para. 2, 0–15 s"
    assert "Jane" not in citations.note(work, ref, False)
    data = publication(study)
    data["sections"] = ["quotes", "citations", "bibliography"]
    data["notes"] = []
    data["selections"][0].update(passages=["1"], figures=[])
    view = preview(study, data)
    assert view["citations"][0]["first"] and len(view["works"]) == 1
    assert view["citations"][0]["locator"].endswith("21")
    assert "PRIVATE_NOTE" not in json.dumps(view)
