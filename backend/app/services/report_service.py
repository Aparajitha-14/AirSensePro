"""
Report Generation System (Sections 39-40).

Builds the report a user downloads or receives by email, in the look of the
dashboard:
  - PDF   (reportlab) -- two pages to read or print
  - Excel (openpyxl)  -- the same numbers, to work with

Both are built from the same context dict: place, indoor, data_source,
generated_at, measured_at, current_aqi, category, health_score, health_status,
parameters, recommendations, predictions, model_version, history (daily averages).
"""
import re
from datetime import timedelta
from html import escape
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.drawing.image import Image as SheetImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate, Flowable, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer,
)

from ..config import REPORTS_DIR
from ..thresholds import get_aqi_category
from .report_style import (
    ASSETS, BRAND, GROUND, INK, INK_2, LEVELS, NAVY, NO_LIMIT, RULE, STATUSES, TILE, VIOLET,
    date_and_time, hour, local_time, number, summarise,
)

DISCLAIMER = "The health score and advice are for information only and do not replace medical advice."


def _file_path(context: dict, suffix: str) -> Path:
    place = re.sub(r"[^\w]+", "-", context["place"]).strip("-") or "Report"
    return REPORTS_DIR / f"{BRAND}_{place}_{local_time(context['generated_at']):%Y-%m-%d_%H%M%S}{suffix}"


def _notes(context: dict, s: dict) -> list[str]:
    notes = []
    if context.get("indoor"):
        notes.append("This device has no particle sensor. Its AQI is worked out from gas readings only.")
    if s["limited"]:
        sources = dict.fromkeys(p["guideline_source"] for p in s["limited"] if p.get("guideline_source"))
        notes.append(f"Limits: {'; '.join(sources)}.")
    if s["preds"]:
        notes.append("The forecast follows the usual course of a day from the last reading." if context.get("indoor")
                     else "The forecast is made by a model trained on the station’s own history.")
    return notes + [DISCLAIMER]


# ── PDF ─────────────────────────────────────────────────────────────

LIGHT, REGULAR, MEDIUM = "Onest-Light", "Onest", "Onest-Medium"
for _name, _file in ((LIGHT, "Light"), (REGULAR, "Regular"), (MEDIUM, "Medium")):
    pdfmetrics.registerFont(TTFont(_name, str(ASSETS / "fonts" / f"Onest-{_file}.ttf")))

PAGE_W, PAGE_H = A4
MARGIN = 40
WIDTH = PAGE_W - 2 * MARGIN
RADIUS = 6


def _style(size: float, leading: float, color: str = INK, font: str = REGULAR, **more) -> ParagraphStyle:
    return ParagraphStyle(f"{font}{size}{color}", fontName=font, fontSize=size, leading=leading,
                          textColor=HexColor(color), **more)


H1 = _style(33, 37)
LEAD = _style(18, 23, font=LIGHT)
H2 = _style(17, 21)
BODY = _style(10.5, 15)
SMALL = _style(8.5, 12.5, INK_2)


def _rich(text) -> str:
    """Escapes text and replaces the two characters the Onest font does not have."""
    text = escape(str(text))
    text = re.sub("[µμ]", '<font name="Helvetica">µ</font>', text)
    return text.replace("₂", '<sub rise="1.5" size="6.5">2</sub>')


def _text(c: Canvas, x: float, y: float, text: str, size: float, color: str = INK, font: str = REGULAR, align: str = "left"):
    """One line of text, y measured to the baseline. Handles the same characters as _rich."""
    p = Paragraph(_rich(text), ParagraphStyle("line", fontName=font, fontSize=size, leading=size * 1.2, textColor=HexColor(color)))
    p.wrap(1000, 100)
    width = p.minWidth() if " " not in str(text) else sum(pdfmetrics.stringWidth(ch, font, size) for ch in str(text))
    p.drawOn(c, x - (width if align == "right" else width / 2 if align == "center" else 0), y - size * 0.2 - 0.6)


def _logo(c: Canvas, x: float, y: float, height: float, color: str = INK):
    """The three bars, as in the menu of the dashboard. x, y is the top left corner."""
    k = height / 30
    c.saveState()
    c.translate(x, y)
    c.scale(k, -k)
    c.setFillColor(HexColor(color))
    for left, middle, angle, alpha in ((1, 5.5, 0, 0.35), (9, 13.5, 12, 0.6), (18, 22.5, 24, 1)):
        c.saveState()
        c.setFillAlpha(alpha)
        c.translate(middle, 15)
        c.rotate(angle)
        c.translate(-middle, -15)
        c.roundRect(left, 1, 9, 28, 4.5, stroke=0, fill=1)
        c.restoreState()
    c.restoreState()


def _box(c: Canvas, x: float, y: float, w: float, h: float, color: str, radius: float = RADIUS):
    c.setFillColor(HexColor(color))
    c.roundRect(x, y, w, h, radius, stroke=0, fill=1)


def _dot(c: Canvas, x: float, y: float, color: str, r: float = 2.6):
    c.setFillColor(HexColor(color))
    c.circle(x, y, r, stroke=0, fill=1)


class _Cover:
    """The grey top of page 1: name, headline, the 3D form in the colour of the air, and the AQI."""

    TITLE_W, LEAD_W = 345, 285

    def __init__(self, context: dict, s: dict):
        self.context, self.s = context, s
        self.title = Paragraph(_rich(s["title"]), H1)
        self.lead = Paragraph(_rich(s["lead"]), LEAD)
        self.title_h = self.title.wrap(self.TITLE_W, 400)[1]
        self.lead_h = self.lead.wrap(self.LEAD_W, 400)[1] if s["lead"] else 0
        self.height = max(330, 84 + self.title_h + 8 + self.lead_h + 116)

    def draw(self, c: Canvas):
        s, bottom = self.s, PAGE_H - self.height
        key, _, tint = LEVELS.get(self.context["category"], LEVELS["Good"])
        c.saveState()
        c.setFillColor(HexColor(GROUND))
        c.rect(0, bottom, PAGE_W, self.height, stroke=0, fill=1)
        # Moved to the right, away from the text. The page edge cuts off the rest.
        c.drawImage(str(ASSETS / "email" / f"air-{key}.jpg"), 90, bottom, PAGE_W, PAGE_W * 500 / 1200)

        top = PAGE_H - 34
        _logo(c, MARGIN, top, 21)
        _text(c, MARGIN + 31, top - 16.5, BRAND, 16, font=MEDIUM)
        _text(c, PAGE_W - MARGIN, top - 9, "Air quality report", 10, align="right")
        _text(c, PAGE_W - MARGIN, top - 22, date_and_time(self.context["generated_at"]), 9, INK_2, align="right")

        y = PAGE_H - 84 - self.title_h
        self.title.drawOn(c, MARGIN, y)
        if s["lead"]:
            y -= 8 + self.lead_h
            self.lead.drawOn(c, MARGIN, y)

        # The AQI, on the lower edge of the picture
        h = 64
        label_w = max(pdfmetrics.stringWidth(t, REGULAR, 10.5) for t in (s["aqi_label"], self.context["category"]))
        number_w = pdfmetrics.stringWidth(str(s["aqi"]), LIGHT, 44)
        _box(c, MARGIN, bottom + 18, 18 + number_w + 14 + label_w + 24, h, tint)
        _text(c, MARGIN + 18, bottom + 18 + 17, str(s["aqi"]), 44, font=LIGHT)
        _text(c, MARGIN + 32 + number_w, bottom + 18 + 35, s["aqi_label"], 10.5, font=MEDIUM)
        _text(c, MARGIN + 32 + number_w, bottom + 18 + 20, self.context["category"], 10.5)
        c.restoreState()


class _Tiles(Flowable):
    GAP, H = 10, 78

    def __init__(self, items: list[tuple[str, str, str]]):
        super().__init__()
        self.items = items

    def wrap(self, *_):
        return WIDTH, self.H

    def draw(self):
        w = (WIDTH - self.GAP * (len(self.items) - 1)) / len(self.items)
        for i, (label, value, note) in enumerate(self.items):
            x = i * (w + self.GAP)
            _box(self.canv, x, 0, w, self.H, TILE)
            _text(self.canv, x + 14, self.H - 20, label, 9.5)
            _text(self.canv, x + 14, 27, value, 25)
            _text(self.canv, x + 14, 12, note, 8.5, INK_2)


class _Readings(Flowable):
    """One line per reading, with a bar that shows how much of the limit is used."""

    ROW, HEAD = 25, 18

    def __init__(self, rows: list[dict]):
        super().__init__()
        self.rows = rows

    def wrap(self, *_):
        return WIDTH, self.HEAD + self.ROW * len(self.rows)

    def draw(self):
        c = self.canv
        columns = (0, 118, 212, 306, WIDTH - 82)
        y = self.HEAD + self.ROW * len(self.rows)
        for x, label in zip(columns, ("Reading", "Measured", "Limit", "Share of the limit", "Status")):
            _text(c, x, y - 10, label, 8.5, INK_2)
        y -= self.HEAD
        for p in self.rows:
            label, color = STATUSES.get(p["status"], NO_LIMIT)
            unit = "" if p["unit"] == "index" else f" {p['unit']}"
            c.setStrokeColor(HexColor(RULE))
            c.setLineWidth(0.7)
            c.line(0, y, WIDTH, y)
            base = y - 16
            _text(c, columns[0], base, p["parameter"], 10.5, font=MEDIUM)
            _text(c, columns[1], base, f"{number(p['value'])}{unit}", 10.5)
            _text(c, columns[2], base, f"{number(p['guideline_value'])}{unit}", 10.5, INK_2)
            # The bar ends at 1.6 times the limit, the mark sits on the limit
            share, bar_w = p["value"] / p["guideline_value"], 104
            _box(c, columns[3], base + 1.5, bar_w, 4, RULE, 2)
            if share > 0:
                _box(c, columns[3], base + 1.5, max(4, min(share / 1.6, 1) * bar_w), 4, color, 2)
            c.setFillColor(HexColor(INK))
            c.rect(columns[3] + bar_w / 1.6, base - 1.5, 1, 10, stroke=0, fill=1)
            _dot(c, columns[4] + 3, base + 3.5, color)
            _text(c, columns[4] + 11, base, label, 10)
            y -= self.ROW


class _Others(Flowable):
    """Readings without a limit, on one line."""

    def __init__(self, rows: list[dict]):
        super().__init__()
        self.rows = rows

    def wrap(self, *_):
        return WIDTH, 42

    def draw(self):
        c, step = self.canv, WIDTH / max(3, len(self.rows))
        c.setStrokeColor(HexColor(RULE))
        c.setLineWidth(0.7)
        c.line(0, 42, WIDTH, 42)
        for i, p in enumerate(self.rows):
            _text(c, i * step, 24, p["parameter"], 8.5, INK_2)
            _text(c, i * step, 7, f"{number(p['value'])} {p['unit']}", 13)


class _Forecast(Flowable):
    """Navy panel with one bar per hour, in the colour of its category."""

    H = 198

    def __init__(self, s: dict):
        super().__init__()
        self.s = s

    def wrap(self, *_):
        return WIDTH, self.H

    def draw(self):
        c, preds = self.canv, self.s["preds"]
        _box(c, 0, 0, WIDTH, self.H, NAVY, 16)
        _text(c, 22, self.H - 34, "Next 24 hours", 17, "#ffffff")
        _text(c, 22, self.H - 52, self.s["forecast_line"], 10, "#ccd2de")
        left, right, floor, room = 48, WIDTH - 22, 34, 88
        top = max(p["predicted_aqi"] for p in preds) or 1
        step = next(v for v in (10, 20, 25, 50, 100, 200) if top / v <= 4)
        scale = room / (step * -(-top // step))
        c.setLineWidth(0.5)
        value = 0
        while value * scale <= room + 0.1:
            y = floor + value * scale
            c.setStrokeColor(HexColor("#333d59"))
            c.line(left, y, right, y)
            _text(c, left - 8, y - 3, str(value), 8, "#b4bccb", align="right")
            value += step
        slot = (right - left) / len(preds)
        for i, p in enumerate(preds):
            x, h = left + i * slot, max(2, p["predicted_aqi"] * scale)
            category, _ = get_aqi_category(p["predicted_aqi"])
            _box(c, x + 1.5, floor, slot - 3, h, LEVELS[category][1], min(2.5, h / 2))
            if i % 4 == 0:
                _text(c, x + 1.5, floor - 15, hour(p["forecast_timestamp"]), 8, "#b4bccb")


class _History(Flowable):
    """Line of daily averages."""

    H = 152

    def __init__(self, days: list[tuple]):
        super().__init__()
        self.days = days

    def wrap(self, *_):
        return WIDTH, self.H

    def draw(self):
        c, days = self.canv, self.days
        _box(c, 0, 0, WIDTH, self.H, TILE, 16)
        average = sum(v for _, v in days) / len(days)
        _text(c, 22, self.H - 34, "Daily average AQI", 17)
        _text(c, 22, self.H - 51, f"{len(days)} days with readings, {round(average)} on average.", 10, INK_2)
        left, right, floor, room = 48, WIDTH - 22, 30, 58
        top = max(v for _, v in days) or 1
        step = next(v for v in (10, 20, 25, 50, 100, 200) if top / v <= 3)
        scale = room / (step * -(-top // step))
        c.setLineWidth(0.5)
        value = 0
        while value * scale <= room + 0.1:
            y = floor + value * scale
            c.setStrokeColor(HexColor("#d3d7de"))
            c.line(left, y, right, y)
            _text(c, left - 8, y - 3, str(value), 8, INK_2, align="right")
            value += step
        first, span = days[0][0], (days[-1][0] - days[0][0]).days
        points = [(left + (right - left) * (day - first).days / span, floor + v * scale) for day, v in days]
        path = c.beginPath()
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        c.setStrokeColor(HexColor(VIOLET))
        c.setLineWidth(1.8)
        c.setLineJoin(1)
        c.setLineCap(1)
        c.drawPath(path)
        _dot(c, *points[-1], VIOLET, 3)
        ticks = min(5, span + 1)
        for i in range(ticks):
            offset = round(span * i / (ticks - 1))
            day = first + timedelta(days=offset)
            align = "left" if i == 0 else "right" if i == ticks - 1 else "center"
            _text(c, left + (right - left) * offset / span, floor - 15, f"{day.day} {day:%b}", 8, INK_2, align=align)


class _Hours(Flowable):
    """The 24 forecast hours as a compact table: three columns, read downwards."""

    ROW, COLUMNS = 18, 3

    def __init__(self, preds: list[dict]):
        super().__init__()
        self.preds = preds
        self.rows = -(-len(preds) // self.COLUMNS)

    def wrap(self, *_):
        return WIDTH, self.ROW * self.rows

    def draw(self):
        c, gap = self.canv, 22
        w = (WIDTH - gap * (self.COLUMNS - 1)) / self.COLUMNS
        for i, p in enumerate(self.preds):
            column, row = divmod(i, self.rows)
            x, y = column * (w + gap), self.ROW * (self.rows - row)
            category, _ = get_aqi_category(p["predicted_aqi"])
            c.setStrokeColor(HexColor(RULE))
            c.setLineWidth(0.7)
            c.line(x, y, x + w, y)
            _text(c, x, y - 12.5, hour(p["forecast_timestamp"]), 9.5, INK_2)
            _text(c, x + 62, y - 12.5, str(round(p["predicted_aqi"])), 9.5, font=MEDIUM, align="right")
            _dot(c, x + 75, y - 9.3, LEVELS[category][1], 2.3)
            _text(c, x + 82, y - 12.5, "Sensitive groups" if "Sensitive" in category else category, 9)


class _NumberedCanvas(Canvas):
    """Writes the footer once the number of pages is known."""

    footer = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for i, page in enumerate(self._pages, 1):
            self.__dict__.update(page)
            self.setStrokeColor(HexColor(RULE))
            self.setLineWidth(0.7)
            self.line(MARGIN, 44, PAGE_W - MARGIN, 44)
            _logo(self, MARGIN, 34, 11)
            _text(self, MARGIN + 18, 25, self.footer, 8.5, INK_2)
            _text(self, PAGE_W - MARGIN, 25, f"Page {i} of {len(self._pages)}", 8.5, INK_2, align="right")
            super().showPage()
        super().save()


def _daily(context: dict) -> list[tuple]:
    return [(local_time(h["timestamp"]).date(), h["aqi"]) for h in context.get("history", []) if h.get("aqi") is not None]


def build_pdf_report(context: dict) -> Path:
    path = _file_path(context, ".pdf")
    s = summarise(context)
    cover = _Cover(context, s)

    def running_head(c: Canvas, _doc):
        _logo(c, MARGIN, PAGE_H - 34, 16)
        _text(c, MARGIN + 25, PAGE_H - 46.5, BRAND, 12.5, font=MEDIUM)
        _text(c, PAGE_W - MARGIN, PAGE_H - 46.5, context["place"], 9.5, INK_2, align="right")

    frame = dict(leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    floor = 58
    doc = BaseDocTemplate(
        str(path), pagesize=A4, title=f"{BRAND} air quality report: {context['place']}", author=BRAND,
        subject=f"AQI {s['aqi']}, {context['category']}", creator=BRAND,
        pageTemplates=[
            PageTemplate("cover", Frame(MARGIN, floor, WIDTH, PAGE_H - cover.height - 18 - floor, **frame),
                         onPage=lambda c, _doc: cover.draw(c)),
            PageTemplate("page", Frame(MARGIN, floor, WIDTH, PAGE_H - 72 - floor, **frame), onPage=running_head),
        ],
    )

    source = f"{context['place']}, {context.get('data_source', 'Local Sensor').lower()}. Measured {date_and_time(s['measured'])}."
    tiles = [
        ("Health score", number(context["health_score"]), f"{context['health_status']}, out of 100"),
        ("Within limit", str(s["within"]), f"of {len(s['limited'])} readings"),
    ]
    if s["worst"]:
        tiles.append(("Worst hour ahead", str(round(s["worst"]["predicted_aqi"])), f"AQI at {hour(s['worst']['forecast_timestamp'])}"))

    story = [NextPageTemplate("page"), Paragraph(_rich(source), SMALL), Spacer(1, 10), _Tiles(tiles)]
    if s["limited"]:
        story += [Spacer(1, 20), Paragraph(_rich(s["readings_title"]), H2), Spacer(1, 8), _Readings(s["limited"])]
    if s["others"]:
        story += [_Others(s["others"])]

    details = []
    if s["preds"]:
        details += [_Forecast(s), Spacer(1, 12)]
    days = _daily(context)
    if len(days) > 1:
        details += [_History(days), Spacer(1, 12)]
    if s["advice"]:
        lines = [Paragraph("What to do", H2), Spacer(1, 4)]
        for text in s["advice"]:
            lines += [_Bullet(text)]
        details += [Spacer(1, 6), KeepTogether(lines), Spacer(1, 12)]
    if s["preds"]:
        details += [KeepTogether([Paragraph("Hour by hour", H2), Spacer(1, 8), _Hours(s["preds"])]), Spacer(1, 10)]
    if details:
        story += [PageBreak(), *details]
    else:
        story += [Spacer(1, 16)]
    story.append(KeepTogether([Paragraph(" ".join(_rich(n) for n in _notes(context, s)), SMALL)]))

    canvas = type("ReportCanvas", (_NumberedCanvas,), {"footer": f"{BRAND}, {date_and_time(context['generated_at'])}"})
    doc.build(story, canvasmaker=canvas)
    return path


class _Bullet(Flowable):
    def __init__(self, text: str):
        super().__init__()
        self.p = Paragraph(_rich(text), BODY)

    def wrap(self, width, height):
        self.h = self.p.wrap(width - 14, height)[1]
        return width, self.h + 5

    def draw(self):
        _dot(self.canv, 3, self.h + 5 - 9.5, VIOLET, 2.2)
        self.p.drawOn(self.canv, 14, 3)


# ── Excel ───────────────────────────────────────────────────────────

def _fill(color: str) -> PatternFill:
    return PatternFill("solid", fgColor=color.lstrip("#"))


def _font(size: float = 11, color: str = INK, bold: bool = False) -> Font:
    return Font(name="Calibri", size=size, color=color.lstrip("#"), bold=bold)


def _table(ws, columns: list[tuple[str, int, str]], rows: list[list], top: int = 1) -> None:
    """columns: (heading, width, number format). Left-aligned text, right-aligned numbers."""
    line = Side(style="thin", color=RULE.lstrip("#"))
    for i, (heading, width, _) in enumerate(columns, 1):
        cell = ws.cell(top, i, heading)
        cell.font, cell.fill = _font(11, "#ffffff", True), _fill(NAVY)
        numeric = any(isinstance(r[i - 1], (int, float)) for r in rows)
        cell.alignment = Alignment(horizontal="right" if numeric else "left", vertical="center", indent=1)
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.row_dimensions[top].height = 24
    for y, row in enumerate(rows, top + 1):
        ws.row_dimensions[y].height = 20
        for i, value in enumerate(row, 1):
            cell = ws.cell(y, i, value)
            cell.font, cell.border = _font(), Border(bottom=line)
            cell.alignment = Alignment(horizontal="right" if isinstance(value, (int, float)) else "left", vertical="center", indent=1)
            if columns[i - 1][2]:
                cell.number_format = columns[i - 1][2]


def _tint(cell, category: str) -> None:
    cell.fill = _fill(LEVELS.get(category, LEVELS["Good"])[2])


def _line_chart(ws, title: str, column: int, last_row: int, anchor: str, number_format: str) -> None:
    chart = LineChart()
    chart.title, chart.legend, chart.style = title, None, 2
    chart.height, chart.width = 8.5, 19
    chart.add_data(Reference(ws, min_col=column, min_row=1, max_row=last_row), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=2, max_row=last_row))
    chart.series[0].graphicalProperties.line.solidFill = VIOLET.lstrip("#")
    chart.series[0].graphicalProperties.line.width = 28000
    chart.series[0].smooth = False
    chart.y_axis.scaling.min = 0
    chart.y_axis.majorGridlines.spPr = None
    chart.x_axis.number_format = number_format
    chart.x_axis.delete = chart.y_axis.delete = False
    ws.add_chart(chart, anchor)


def build_excel_report(context: dict) -> Path:
    path = _file_path(context, ".xlsx")
    s = summarise(context)
    zone = f"{s['measured']:%Z}"
    naive = lambda value: local_time(value).replace(tzinfo=None)

    wb = Workbook()
    wb.properties.creator, wb.properties.title = BRAND, f"{BRAND} air quality report: {context['place']}"

    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    for column, width in zip("ABCD", (24, 30, 18, 18)):
        ws.column_dimensions[column].width = width
    for row in range(1, 7):
        for column in range(1, 5):
            ws.cell(row, column).fill = _fill(GROUND)
    logo = SheetImage(str(ASSETS / "brand" / "logo.png"))
    logo.width, logo.height = 34, 30
    ws.add_image(logo, "A1")
    ws.row_dimensions[1].height = 28
    ws["A1"] = f"          {BRAND}"
    ws["A1"].font, ws["A1"].alignment = _font(16, bold=True), Alignment(vertical="center")
    ws.row_dimensions[2].height = 10
    ws.merge_cells("A3:D3")
    ws["A3"], ws["A3"].font = s["title"], _font(22)
    ws["A3"].alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[3].height = 32 if len(s["title"]) < 48 else 62
    ws.merge_cells("A4:D4")
    ws["A4"], ws["A4"].font = s["lead"], _font(13)
    ws["A4"].alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[4].height = 22 if len(s["lead"]) < 75 else 40
    ws["A5"], ws["A5"].font = f"{context['place']}, measured {date_and_time(s['measured'])}", _font(11, INK_2)
    ws["A5"].data_type = "s"  # a device name that starts with "=" is not a formula

    facts = [
        (s["aqi_label"], s["aqi"]), ("Category", context["category"]),
        ("Health score, out of 100", context["health_score"]), ("Health status", context["health_status"]),
        ("Readings within limit", f"{s['within']} of {len(s['limited'])}"),
    ]
    if s["worst"]:
        facts.append(("Worst hour ahead", f"AQI {round(s['worst']['predicted_aqi'])} at {hour(s['worst']['forecast_timestamp'])}"))
    facts += [("Data source", context.get("data_source", "Local Sensor")), ("Report made", date_and_time(context["generated_at"]))]
    line = Border(bottom=Side(style="thin", color=RULE.lstrip("#")))
    row = 8
    for label, value in facts:
        a, b = ws.cell(row, 1, label), ws.cell(row, 2, value)
        a.font, b.font = _font(11, INK_2), _font(11, bold=row == 8)
        a.border = b.border = line
        a.alignment = b.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[row].height = 21
        if label == "Category":
            _tint(b, context["category"])
        row += 1
    for title, texts in (("What to do", s["advice"]), ("About this report", _notes(context, s))):
        if not texts:
            continue
        row += 1
        ws.cell(row, 1, title).font = _font(15)
        ws.row_dimensions[row].height = 26
        for text in texts:
            row += 1
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
            ws.cell(row, 1, text).font = _font(11, INK if title == "What to do" else INK_2)
            ws.cell(row, 1).alignment = Alignment(vertical="center", wrap_text=True)
            ws.row_dimensions[row].height = 20 if len(text) < 95 else 36

    ws = wb.create_sheet("Readings")
    rows = [[p["parameter"], p["value"], "" if p["unit"] == "index" else p["unit"], p.get("guideline_value"),
             p["value"] / p["guideline_value"] if p.get("guideline_value") else None,
             STATUSES.get(p["status"], NO_LIMIT)[0], p.get("guideline_source") if p.get("guideline_value") else None]
            for p in s["limited"] + s["others"]]
    _table(ws, [("Reading", 18, ""), ("Measured", 13, "#,##0.###"), ("Unit", 10, ""), ("Limit", 11, "#,##0.###"),
                ("Share of limit", 16, "0%"), ("Status", 16, ""), ("Source of the limit", 52, "")], rows)
    ws.freeze_panes = "B2"

    if s["preds"]:
        ws = wb.create_sheet("Next 24 hours")
        rows = [[naive(p["forecast_timestamp"]), round(p["predicted_aqi"]), get_aqi_category(p["predicted_aqi"])[0]] for p in s["preds"]]
        _table(ws, [(f"Time ({zone})", 20, "d mmm, h AM/PM"), ("AQI", 10, "0"), ("Category", 32, "")], rows)
        for y, r in enumerate(rows, 2):
            _tint(ws.cell(y, 3), r[2])
        ws.freeze_panes = "A2"
        _line_chart(ws, "Forecast AQI", 2, len(rows) + 1, "E2", "h AM/PM")

    if context.get("history"):
        ws = wb.create_sheet("Daily averages")
        names = {"aqi": "AQI", "pm25": "PM2.5 (µg/m³)", "pm10": "PM10 (µg/m³)", "co": "CO (ppm)", "tvoc": "TVOC (ppb)"}
        keys = [k for k in names if k in context["history"][0]]
        rows = [[naive(h["timestamp"]).replace(hour=0, minute=0), *(round(h[k], 2) for k in keys)] for h in context["history"]]
        _table(ws, [("Date", 16, "d mmm yyyy"), *((names[k], 17, "0" if k == "aqi" else "0.0#") for k in keys)], rows)
        ws.freeze_panes = "B2"
        if len(rows) > 1:
            _line_chart(ws, "Daily average AQI", 2, len(rows) + 1, f"{get_column_letter(len(keys) + 3)}2", "d mmm")

    for ws in wb:
        ws.page_setup.orientation, ws.page_setup.paperSize = "portrait" if ws.title == "Summary" else "landscape", ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.oddFooter.left.text, ws.oddFooter.right.text = f"{BRAND} air quality report", "Page &P of &N"
    wb.save(path)
    return path
