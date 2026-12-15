"""Directed relationship rows. Both renderers use the exact same label geometry."""
from io import BytesIO
from importlib.util import find_spec
from pathlib import Path
import textwrap
from xml.sax.saxutils import escape

from fastapi import HTTPException
from PIL import Image, ImageDraw, ImageFont

FONTS = Path(find_spec("matplotlib").origin).parent / "mpl-data/fonts/ttf"
WIDTH = 2400
INK = "#19382e"
GREEN = "#235b49"
PALE = "#edf5ef"


def layout(lines):
    font = ImageFont.truetype(str(FONTS / "DejaVuSans.ttf"), 49)
    marks = []

    def wrap(value):
        result = []
        for line in textwrap.wrap(value, width=28):
            words = line.split()
            part = ""
            for word in words:
                if font.getlength((part + " " + word).strip()) > 670:
                    if part:
                        result.append(part)
                        part = ""
                    while font.getlength(word) > 670:
                        result.append(word[:12])
                        word = word[12:]
                part = (part + " " + word).strip()
            if part:
                result.append(part)
        return result

    top = 36
    for line in lines:
        left, right = wrap(line["source"]), wrap(line["target"])
        middle = wrap(line["label"]) + wrap(" ".join(f"[{n}]" for n in line["references"]))
        height = 68 + 64 * max(len(left), len(right), len(middle) + 1)
        bottom = top + height
        for x, labels in ((400, left), (2000, right)):
            marks.append(("rect", x - 364, top, 728, height))
            y = (top + bottom) // 2 - (len(labels) - 1) * 32
            for label in labels:
                marks.append(("text", x, y, label))
                y += 64
        y = (top + bottom) // 2 - len(middle) * 32
        for label in middle:
            marks.append(("text", 1200, y, label))
            y += 64
        marks.append(("arrow", y))
        top = bottom + 36
    if top > 3000:
        raise HTTPException(422, "This figure would be too small to read. Split it into two illustrations.")
    return font, top, marks


def svg(lines):
    _, height, marks = layout(lines)
    result = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
              f'viewBox="0 0 {WIDTH} {height}" font-family="DejaVu Sans, sans-serif" font-size="49">',
              '<rect width="100%" height="100%" fill="#fff"/>']
    for mark, *args in marks:
        if mark == "rect":
            x, y, w, h = args
            result.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="28" fill="{PALE}" '
                          f'stroke="{GREEN}" stroke-width="4"/>')
        elif mark == "arrow":
            y, = args
            result.append(f'<path d="M790 {y} H1580" stroke="{GREEN}" stroke-width="9"/>'
                          f'<path d="M1610 {y} l-56 -26 v52 z" fill="{GREEN}"/>')
        else:
            x, y, label = args
            result.append(f'<text x="{x}" y="{y+17}" text-anchor="middle" fill="{INK}">{escape(label)}</text>')
    return "".join(result) + "</svg>"


def png(lines):
    font, height, marks = layout(lines)
    image = Image.new("RGB", (WIDTH, height), "white")
    draw = ImageDraw.Draw(image)
    for mark, *args in marks:
        if mark == "rect":
            x, y, w, h = args
            draw.rounded_rectangle((x, y, x+w, y+h), 28, fill=PALE, outline=GREEN, width=4)
        elif mark == "arrow":
            y, = args
            draw.line((790, y, 1580, y), GREEN, 9)
            draw.polygon([(1610, y), (1554, y-26), (1554, y+26)], GREEN)
        else:
            x, y, label = args
            draw.text((x, y), label, INK, font=font, anchor="mm")
    buf = BytesIO()
    image.save(buf, format="PNG", dpi=(300, 300))
    return buf.getvalue(), height
