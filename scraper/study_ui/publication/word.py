"""Minimal WordprocessingML package. No template history, thumbnails or private custom parts."""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from lxml import etree as ET

from scraper.study_ui.publication import figures

OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main", "r": OFFICE,
      "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
      "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture"}


def tag(name):
    namespace, _, local = name.partition(":")
    return ET.QName(NS[namespace], local)


def w(parent, name, **attrs):
    return ET.SubElement(parent, tag("w:" + name), {tag("w:" + k): str(v) for k, v in attrs.items()})


def paragraph(parent, style="Normal"):
    p = w(parent, "p")
    w(w(p, "pPr"), "pStyle", val=style)
    return p


def text(parent, value, style=None):
    run = w(parent, "r")
    if style:
        w(w(run, "rPr"), "rStyle", val=style)
    for i, line in enumerate(str(value).splitlines() or [""]):
        if i:
            w(run, "br")
        t = w(run, "t")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = line
    return run


def styles():
    root = ET.Element(tag("w:styles"), nsmap=NS)
    for name, size, color in [
        ("Normal", 23, "20332B"), ("Title", 40, "164834"), ("Heading1", 32, "164834"),
        ("Heading2", 26, "164834"), ("Quote", 22, "374840"), ("Analysis", 23, "20332B"),
        ("Annotation", 23, "674B25"), ("Label", 19, "39614F"), ("FootnoteText", 19, "20332B"),
        ("FootnoteReference", 19, "164834"), ("Hyperlink", 19, "165A66"), ("Bibliography", 22, "20332B"),
    ]:
        char = name in ("FootnoteReference", "Hyperlink")
        style = w(root, "style", type="character" if char else "paragraph", styleId=name)
        if name == "Normal":
            style.set(tag("w:default"), "1")
        w(style, "name", val={"Heading1": "heading 1", "Heading2": "heading 2",
                              "FootnoteText": "footnote text", "FootnoteReference": "footnote reference"}.get(name, name))
        if not char and name != "Normal":
            w(style, "basedOn", val="Normal")
        w(style, "qFormat")
        if not char:
            props = w(style, "pPr")
            if name in ("Label", "Heading1", "Heading2", "Title"):
                w(props, "keepNext")
            w(props, "spacing", before=180 if name.startswith("Heading") else 0, after=100, line=285, lineRule="auto")
            if name == "Quote":
                w(props, "ind", left=460, right=240)
            if name == "Bibliography":
                w(props, "ind", left=420, hanging=420)
            if name.startswith("Heading"):
                w(props, "outlineLvl", val=int(name[-1])-1)
        props = w(style, "rPr")
        w(props, "rFonts", ascii="Cambria", hAnsi="Cambria")
        if name in ("Heading1", "Heading2", "Title", "Label"):
            w(props, "b")
        if name == "Annotation":
            w(props, "i")
        w(props, "color", val=color)
        w(props, "sz", val=size)
        if name == "Hyperlink":
            w(props, "u", val="single")
        if name == "FootnoteReference":
            w(props, "vertAlign", val="superscript")
    return root


def relation(parent, kind, target, external=False):
    identifier = "rId" + str(len(parent) + 1)
    item = ET.SubElement(parent, "Relationship", Id=identifier, Type=OFFICE + "/" + kind, Target=target)
    if external:
        item.set("TargetMode", "External")
    return identifier


def linked(p, rels, value, url):
    if url and url in value:
        start, _, end = value.partition(url)
        text(p, start)
        link = w(p, "hyperlink")
        link.set(tag("r:id"), relation(rels, "hyperlink", url, True))
        text(link, url, "Hyperlink")
        text(p, end)
    else:
        text(p, value)


def drawing(p, index, rid, height):
    def sub(parent, element, **attrs):
        return ET.SubElement(parent, tag(element), attrs)

    w(p[0], "keepNext")
    size = dict(cx="5669280", cy=str(5669280 * height // figures.WIDTH))
    inline = sub(w(w(p, "r"), "drawing"), "wp:inline")
    sub(inline, "wp:extent", **size)
    sub(inline, "wp:docPr", id=str(index), name=f"Figure {index}")
    data = sub(sub(inline, "a:graphic"), "a:graphicData", uri=NS["pic"])
    pic = sub(data, "pic:pic")
    nonvisual = sub(pic, "pic:nvPicPr")
    sub(nonvisual, "pic:cNvPr", id="0", name=f"Figure {index}")
    sub(nonvisual, "pic:cNvPicPr")
    fill = sub(pic, "pic:blipFill")
    sub(fill, "a:blip").set(tag("r:embed"), rid)
    sub(sub(fill, "a:stretch"), "a:fillRect")
    props = sub(pic, "pic:spPr")
    transform = sub(props, "a:xfrm")
    sub(transform, "a:off", x="0", y="0")
    sub(transform, "a:ext", **size)
    sub(sub(props, "a:prstGeom", prst="rect"), "a:avLst")


def render(plan):
    files = {}
    types = ET.Element("Types", xmlns="http://schemas.openxmlformats.org/package/2006/content-types")
    for ext, mime in (("rels", "application/vnd.openxmlformats-package.relationships+xml"),
                      ("xml", "application/xml"), ("png", "image/png")):
        ET.SubElement(types, "Default", Extension=ext, ContentType=mime)
    for name in ("document", "footnotes", "settings", "styles"):
        kind = "document.main" if name == "document" else name
        ET.SubElement(types, "Override", PartName=f"/word/{name}.xml",
                      ContentType=f"application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}+xml")
    root_rels, rels, foot_rels = [ET.Element("Relationships", xmlns=PACKAGE) for _ in range(3)]
    relation(root_rels, "officeDocument", "word/document.xml")
    for name in ("styles", "settings", "footnotes"):
        relation(rels, name, name + ".xml")
    doc = ET.Element(tag("w:document"), nsmap=NS)
    settings = ET.Element(tag("w:settings"), nsmap=NS)
    w(settings, "updateFields", val="true")
    props = w(settings, "footnotePr")
    notes = ET.Element(tag("w:footnotes"), nsmap=NS)
    for i, kind in ((-1, "separator"), (0, "continuationSeparator")):
        w(props, "footnote", id=i)
        w(w(w(w(notes, "footnote", id=i, type=kind), "p"), "r"), kind)
    body = w(doc, "body")
    sections = plan["sections"]
    refs = {c["number"]: c for c in plan["citations"]}
    enabled = any(s["key"] == "citations" for s in sections)
    inline = any(b["citations"] for s in sections for b in s["blocks"])

    def footnote(p, num):
        ref = refs[num]
        run = w(p, "r")
        w(w(run, "rPr"), "rStyle", val="FootnoteReference")
        w(run, "footnoteReference", id=num)
        note = paragraph(w(notes, "footnote", id=num), "FootnoteText")
        mark = w(note, "r")
        w(w(mark, "rPr"), "rStyle", val="FootnoteReference")
        w(mark, "footnoteRef")
        linked(note, foot_rels, " " + ref["note"], ref["url"])

    if sections[0]["key"] == "title":
        text(paragraph(body, "Title"), sections[0]["blocks"][0]["text"])
        sections = sections[1:]
    if sections:
        text(paragraph(body, "Label"), "Contents")
        p = paragraph(body)
        w(w(p, "r"), "fldChar", fldCharType="begin", dirty="true")
        w(w(p, "r"), "instrText").text = ' TOC \\o "1-2" \\h \\z \\u '
        w(w(p, "r"), "fldChar", fldCharType="separate")
        text(p, "   ·   ".join(s["title"] for s in sections if s["key"] != "citations" or not inline))
        w(w(p, "r"), "fldChar", fldCharType="end")
    for section in sections:
        key = section["key"]
        if key == "citations" and inline:
            continue
        text(paragraph(body, "Heading1"), section["title"])
        previous = ""
        for i, block in enumerate(section["blocks"], 1):
            heading = block["heading"]
            if heading and previous != heading:
                text(paragraph(body, "Heading2"), heading)
            previous = heading
            if key == "citations":
                p = paragraph(body)
                text(p, refs[i]["locator"])
                footnote(p, i)
                continue
            if key not in ("bibliography", "title", "question", "method"):
                text(paragraph(body, "Label"), block["role"])
            style = {"quotes": "Quote", "bibliography": "Bibliography", "notes": "Annotation",
                     "title": "Title"}.get(key, "Analysis")
            if n := block.get("figure"):
                raw, height = figures.png(plan["figures"][n-1])
                target = f"media/figure-{n}.png"
                files["word/" + target] = raw
                drawing(paragraph(body), n, relation(rels, "image", target), height)
            p = paragraph(body, style)
            linked(p, rels, block["text"], block.get("url"))
            if enabled:
                for j, num in enumerate(block["citations"]):
                    if j:
                        text(p, ",", "FootnoteReference")
                    footnote(p, num)
    page = w(body, "sectPr")
    w(page, "pgSz", w=12240, h=15840)
    w(page, "pgMar", top=1260, bottom=1260, left=1440, right=1440, header=720, footer=720, gutter=0)
    parts = {"[Content_Types].xml": types, "_rels/.rels": root_rels, "word/document.xml": doc,
             "word/_rels/document.xml.rels": rels, "word/settings.xml": settings, "word/styles.xml": styles(),
             "word/footnotes.xml": notes, "word/_rels/footnotes.xml.rels": foot_rels}
    buf = BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as archive:
        for name, root in parts.items():
            archive.writestr(name, ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True))
        for name, raw in files.items():
            archive.writestr(name, raw)
    return buf.getvalue()
