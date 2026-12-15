"""Render only preview fields. No renderer needs database, filesystem source or network access."""
from io import BytesIO
import json
import re
from xml.sax.saxutils import escape, quoteattr
from zipfile import ZIP_DEFLATED, ZipFile

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Image, KeepTogether, Spacer

from scraper.study_ui.publication import citations, figures, word

MIME = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf", "bib": "application/x-bibtex", "zip": "application/zip",
    "png": "image/png", "svg": "image/svg+xml",
}


def has_notes(plan):
    return any(s["key"] == "citations" for s in plan["sections"])


def markdown(plan):
    def safe(text):
        return re.sub(r"([\\`*_{}\[\]()#+.!|~>-])", r"\\\1", escape(str(text))).replace("\n", "  \n")

    lines = []
    for section in plan["sections"]:
        key = section["key"]
        if key == "title":
            lines.extend(["# " + safe(section["blocks"][0]["text"]), ""])
            continue
        lines.extend(["## " + section["title"], ""])
        prev = ""
        for i, block in enumerate(section["blocks"], 1):
            heading = block["heading"]
            if heading and heading != prev:
                lines.extend(["### " + safe(heading), ""])
            prev = heading
            value = safe(block["text"])
            if key == "citations":
                lines.append(f'<a id="note-{i}"></a>')
            if link := block.get("url"):
                value = value.replace(safe(link), "[Source](<" + link.replace(" ", "%20") + ">)")
            if key != "bibliography":
                lines.extend(["**" + safe(block["role"]) + "**", ""])
            if key == "quotes":
                value = "> " + value.replace("\n", "\n> ")
            if n := block.get("figure"):
                path = f"figures/figure-{n}"
                lines.extend([f"![Figure {n}]({path}.png)", "", f"[Scalable figure]({path}.svg)", ""])
            if has_notes(plan):
                value += "".join(f" [\\[{n}\\]](#note-{n})" for n in block["citations"])
            lines.extend([value, ""])
    lines.append("[BibTeX references](references.bib)")
    if plan["audit"]:
        lines.extend(["", "[Evidence audit](audit.json)"])
    return "\n".join(lines) + "\n"


def archive(plan):
    buf = BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as out:
        out.writestr("manuscript.md", markdown(plan))
        out.writestr("references.bib", citations.bibtex(plan["works"]))
        for n, lines in enumerate(plan["figures"], 1):
            out.writestr(f"figures/figure-{n}.png", figures.png(lines)[0])
            out.writestr(f"figures/figure-{n}.svg", figures.svg(lines))
        if plan["audit"]:
            out.writestr("audit.json", json.dumps(plan["audit"], ensure_ascii=False, indent=2))
    return buf.getvalue()


def pdf(plan):
    for family, filename in (("PonderBody", "DejaVuSerif"), ("PonderHead", "DejaVuSans-Bold"),
                             ("PonderText", "DejaVuSans")):
        pdfmetrics.registerFont(TTFont(family, str(figures.FONTS / (filename + ".ttf"))))
    buf = BytesIO()
    green = colors.HexColor("#184837")
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=60, rightMargin=60, topMargin=64,
                            bottomMargin=62, title="PONDER", author="PONDER")
    styles = {}
    for name, font, size in [("Title", "Head", 21), ("Section", "Head", 16), ("Heading", "Head", 12),
                             ("Body", "Body", 10.5), ("Quote", "Body", 10), ("Credit", "Head", 9),
                             ("Small", "Text", 9), ("Note", "Text", 10), ("Caption", "Head", 9)]:
        styles[name] = ParagraphStyle(name, fontName="Ponder" + font, fontSize=size, leading=size*1.46,
            textColor=green if font == "Head" else colors.HexColor("#6A4521" if name == "Note" else "#1c302a"),
            spaceBefore=10 if name in ("Section", "Heading") else 0, spaceAfter=7,
            leftIndent=20 if name == "Quote" else 0, rightIndent=12 if name == "Quote" else 0,
            keepWithNext=name in ("Section", "Heading", "Credit"), splitLongWords=True)
    flow = []

    def line(value, style, suffix="", link=None, anchor=""):
        content = escape(value).replace("\n", "<br/>")
        if link:
            content = content.replace(escape(link), '<a color="#185b62" href=' + quoteattr(link) + '>' + escape(link) + '</a>')
        flow.append(Paragraph(anchor + content + suffix, styles[style]))

    def footer(canvas, document):
        canvas.setFillColor(green)
        canvas.setFont("PonderHead", 9)
        canvas.drawString(66, 752, "PONDER    /    RESTORATION STUDIES")
        canvas.setStrokeColor(colors.HexColor("#b8cbc1"))
        canvas.line(66, 742, 546, 742)
        canvas.setFont("PonderText", 9)
        canvas.drawRightString(546, 36, str(document.page))

    class Section(Paragraph):
        def draw(self):
            self.canv.bookmarkPage(self.bookmark)
            self.canv.addOutlineEntry(self.getPlainText(), self.bookmark, level=0)
            super().draw()

    for pos, section in enumerate(plan["sections"]):
        key = section["key"]
        if key == "title":
            line(section["blocks"][0]["text"], "Title")
            continue
        h = Section(escape(section["title"]), styles["Section"])
        h.bookmark = "section" + str(pos)
        flow.append(h)
        previous = ""
        for i, block in enumerate(section["blocks"], 1):
            if block["heading"] and block["heading"] != previous:
                line(block["heading"], "Heading")
            previous = block["heading"]
            markers = ""
            if has_notes(plan):
                markers = "".join(f' <a href="#note{n}" color="#185b62">[{n}]</a>' for n in block["citations"])
            if n := block.get("figure"):
                raw, height = figures.png(plan["figures"][n-1])
                width = min(470, 500 * figures.WIDTH / height)
                flow.append(KeepTogether([Image(BytesIO(raw), width, width * height / figures.WIDTH),
                    Spacer(1, 7), Paragraph(escape(block["text"]) + markers, styles["Caption"])]))
                continue
            if key not in ("bibliography", "question", "method"):
                line(block["role"], "Credit", anchor=f'<a name="note{i}"/>' if key == "citations" else "")
            style = {"quotes": "Quote", "notes": "Note", "audit": "Small", "bibliography": "Small",
                     "citations": "Small", "models": "Small"}.get(key, "Body")
            line(block["text"], style, markers, block.get("url"))
    doc.build(flow, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def render(plan, kind, index=None):
    if kind == "png":
        return figures.png(plan["figures"][index-1])[0]
    if kind == "svg":
        return figures.svg(plan["figures"][index-1]).encode()
    if kind == "bib":
        return citations.bibtex(plan["works"])
    return {"docx": word.render, "pdf": pdf, "zip": archive}[kind](plan)
