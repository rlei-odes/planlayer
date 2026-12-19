"""A presentation in Planlayer's slide design: the template, Plus Jakarta Sans embedded, and the
pieces slides are made of: a dark or light slide with its label, title and footer, text, chevrons,
dots and bars. Positions and sizes are EMU (914,400 to the inch), as PowerPoint keeps them."""

import io
from functools import cache
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Emu, Pt

from planlayer.slides.eot import eot

ASSETS = Path(__file__).parent / "assets"
FONT = "Plus Jakarta Sans"

# The palette of Planlayer's slides, the app's accent among them.
NAVY, LIGHT, WHITE = "141A33", "F7F8FC", "FFFFFF"
ACCENT, ACCENT_ON_DARK, SUB_ON_DARK = "2446A8", "8AA4FF", "A7B0D1"
BODY, MUTED, EDGE = "4A5373", "7A829E", "E2E6F0"

MARGIN = 812_800  # left and right
LABEL_Y, TITLE_Y, CONTENT_Y, FOOT_Y = 812_800, 1_125_728, 2_000_000, 6_258_561


# python-pptx's colour carries no annotations.
_Color: Any = RGBColor


def rgb(hex_color: str) -> RGBColor:
    red, green, blue = bytes.fromhex(hex_color)
    color: RGBColor = _Color(red, green, blue)
    return color


@cache
def _font(name: str) -> bytes:
    return eot((ASSETS / name).read_bytes())


class Deck:
    """A presentation being made; ``save`` gives its bytes."""

    def __init__(self, title: str) -> None:
        self.prs: Any = Presentation(str(ASSETS / "template.pptx"))
        self.width = int(self.prs.slide_width or 0)
        self.height = int(self.prs.slide_height or 0)
        self.prs.core_properties.title = title
        self.prs.core_properties.author = "Planlayer"
        self.prs.core_properties.comments = (
            "Plus Jakarta Sans is embedded in this presentation under the SIL Open Font License "
            "1.1, Copyright 2020 The Plus Jakarta Sans Project Authors "
            "(https://github.com/tokotype/PlusJakartaSans)."
        )
        self._embed_font()

    def _embed_font(self) -> None:
        """Plus Jakarta Sans, regular and bold, whole: PowerPoint shows the slides in it on
        machines without the font."""
        part = self.prs.part
        ids = []
        for n, name in enumerate(("PlusJakartaSans-Regular.ttf", "PlusJakartaSans-Bold.ttf"), 1):
            font = Part(
                PackURI(f"/ppt/fonts/font{n}.fntdata"),
                "application/x-fontdata",
                part.package,
                _font(name),
            )
            ids.append(part.relate_to(font, RT.FONT))
        root = part._element
        fonts = OxmlElement("p:embeddedFontLst")
        entry = OxmlElement("p:embeddedFont")
        fonts.append(entry)
        face = OxmlElement("p:font")
        for key, value in (("typeface", FONT), ("pitchFamily", "34"), ("charset", "0")):
            face.set(key, value)
        entry.append(face)
        for tag, rid in (("p:regular", ids[0]), ("p:bold", ids[1])):
            style_part = OxmlElement(tag)
            style_part.set(qn("r:id"), rid)
            entry.append(style_part)
        # Its place in the schema: right after the notes size.
        root.find(qn("p:notesSz")).addnext(fonts)
        root.set("embedTrueTypeFonts", "1")

    def slide(self, *, dark: bool, label: str, title: str) -> Any:
        """A slide with its background, the label above its title and, on a light slide, the
        Planlayer mark and the page number at its foot."""
        s = self.prs.slides.add_slide(self.prs.slide_layouts[0])
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = rgb(NAVY if dark else LIGHT)
        self.text(s, MARGIN, LABEL_Y, 9_000_000, 240_000, label.upper(), 11,
                  ACCENT_ON_DARK if dark else ACCENT, bold=True)  # fmt: skip
        size, color = (44, WHITE) if dark else (32, NAVY)
        self.text(s, MARGIN, TITLE_Y, self.width - 2 * MARGIN, 640_000, title, size, color,
                  bold=True)  # fmt: skip
        if not dark:
            s.shapes.add_picture(str(ASSETS / "logo.png"), Emu(MARGIN), Emu(6_273_800),
                                 Emu(152_400), Emu(152_400))  # fmt: skip
            self.text(s, 1_041_400, FOOT_Y, 1_500_000, 208_280, "Planlayer", 10, MUTED)
            number = str(len(self.prs.slides))
            self.text(s, self.width - MARGIN - 900_000, FOOT_Y, 900_000, 208_280, number, 10, MUTED,
                      align=PP_ALIGN.RIGHT)  # fmt: skip
        return s

    def text(
        self,
        s: Any,
        x: int,
        y: int,
        w: int,
        h: int,
        content: str,
        size: float,
        color: str,
        *,
        bold: bool = False,
        align: PP_ALIGN = PP_ALIGN.LEFT,
        anchor: MSO_ANCHOR = MSO_ANCHOR.TOP,
        wrap: bool = True,
    ) -> Any:
        box = s.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
        frame = box.text_frame
        frame.word_wrap = wrap
        frame.vertical_anchor = anchor
        frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
        paragraph = frame.paragraphs[0]
        paragraph.alignment = align
        run = paragraph.add_run()
        run.text = content
        style(run, size, color, bold)
        return box

    def chevron(
        self, s: Any, x: int, y: int, w: int, h: int, fill: str, edge: str | None = None
    ) -> Any:
        """A chevron, notched on the left, pointing right: the shape of a goal's row."""
        shape = s.shapes.add_shape(MSO_SHAPE.CHEVRON, Emu(x), Emu(y), Emu(w), Emu(h))
        shape.adjustments[0] = 0.28 * h / min(w, h)  # the notch: about a quarter of its height
        shape.fill.solid()
        shape.fill.fore_color.rgb = rgb(fill)
        if edge:
            shape.line.color.rgb = rgb(edge)
            shape.line.width = Pt(0.75)
        else:
            shape.line.fill.background()
        shape.shadow.inherit = False
        return shape

    def block(self, s: Any, kind: MSO_SHAPE, x: int, y: int, w: int, h: int, fill: str) -> Any:
        """A filled shape without an outline: a dot, a bar."""
        shape = s.shapes.add_shape(kind, Emu(x), Emu(y), Emu(w), Emu(h))
        shape.fill.solid()
        shape.fill.fore_color.rgb = rgb(fill)
        shape.line.fill.background()
        shape.shadow.inherit = False
        return shape

    def save(self) -> bytes:
        out = io.BytesIO()
        self.prs.save(out)
        return out.getvalue()


def style(run: Any, size: float, color: str, bold: bool) -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = FONT
    run.font.color.rgb = rgb(color)
