"""PDF rendering of reports (ReportLab). Layout: header block, summary, optional chart, data table."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Line, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.reports import PDF_MAX_ROWS, Report, format_generated

SERIES_COLORS = [colors.HexColor(c) for c in ("#1f5fa8", "#c0392b", "#16a085", "#8e44ad", "#d35400", "#2c3e50")]


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Title"], fontSize=16, spaceAfter=4, alignment=0),
        "meta": ParagraphStyle("m", parent=base["Normal"], fontSize=8.5, leading=11),
        "note": ParagraphStyle("n", parent=base["Normal"], fontSize=8, leading=10, textColor=colors.HexColor("#7a4b00")),
        "cell": ParagraphStyle("c", parent=base["Normal"], fontSize=6.8, leading=8),
        "head": ParagraphStyle("h", parent=base["Normal"], fontSize=7, leading=8.5, textColor=colors.white,
                               fontName="Helvetica-Bold"),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontSize=11, spaceBefore=6, spaceAfter=3),
    }


def _esc(value: Any) -> str:
    text = "" if value is None else ("yes" if value is True else "no" if value is False else str(value))
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# Candidate tick spacings (seconds); the first giving at most ~8 ticks over the plotted period is used.
TICK_STEPS = (10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 2 * 86400, 7 * 86400)


def _time_ticks(t_start: float, t_end: float, tz: ZoneInfo, target: int = 8) -> tuple[list[float], str]:
    """Tick positions (epoch seconds) aligned to local clock boundaries, and the strftime format for them."""
    span = max(t_end - t_start, 1.0)
    step = next((s for s in TICK_STEPS if span / s <= target), TICK_STEPS[-1])
    offset = datetime.fromtimestamp(t_start, tz).utcoffset()
    off = offset.total_seconds() if offset else 0.0
    first = -(-(t_start + off) // step) * step - off  # ceil to a local boundary
    ticks = [first + i * step for i in range(int((t_end - first) // step) + 1)]
    if step < 60:
        fmt = "%H:%M:%S"
    elif step >= 86400:
        fmt = "%Y-%m-%d"
    elif span > 86400:
        fmt = "%m-%d %H:%M"
    else:
        fmt = "%H:%M"
    return ticks, fmt


def _chart(report: Report, width: float) -> Drawing | None:
    chart = report.chart
    if not chart or not any(chart["series"].values()):
        return None
    tz: ZoneInfo = chart["tz"]
    height = 62 * mm
    d = Drawing(width, height)
    lp = LinePlot()
    lp.x, lp.y, lp.width, lp.height = 40, 30, width - 60, height - 46
    data, labels = [], []
    # A line is drawn per contiguous segment, so gaps in the data stay visibly empty.
    for i, (label, pts) in enumerate(chart["series"].items()):
        segment: list[tuple[float, float]] = []
        for t, v in pts:
            if v is None:
                if segment:
                    data.append(segment)
                    labels.append(i)
                segment = []
            else:
                segment.append((t.timestamp(), v))
        if segment:
            data.append(segment)
            labels.append(i)
    lp.data = data
    for idx, series_idx in enumerate(labels):
        lp.lines[idx].strokeColor = SERIES_COLORS[series_idx % len(SERIES_COLORS)]
        lp.lines[idx].strokeWidth = 0.8
    values = [v for seg in data for _, v in seg]
    lo, hi = chart["limits"]
    bounds = values + [x for x in (lo, hi) if x is not None]
    pad = max(0.5, (max(bounds) - min(bounds)) * 0.1)
    lp.yValueAxis.valueMin, lp.yValueAxis.valueMax = min(bounds) - pad, max(bounds) + pad
    # The x axis covers the whole report period, so periods without data are visible as empty space.
    xs = [x for seg in data for x, _ in seg]
    t_start = min([chart["start"].timestamp(), *xs]) if chart.get("start") else min(xs)
    t_end = max([chart["end"].timestamp(), *xs]) if chart.get("end") else max(xs)
    if t_end <= t_start:
        t_end = t_start + 60
    ticks, fmt = _time_ticks(t_start, t_end, tz)
    lp.xValueAxis.valueMin, lp.xValueAxis.valueMax = t_start, t_end
    lp.xValueAxis.valueSteps = ticks
    lp.xValueAxis.labelTextFormat = lambda v: f"{datetime.fromtimestamp(v, tz):{fmt}}"
    lp.xValueAxis.labels.fontSize = lp.yValueAxis.labels.fontSize = 6.5
    d.add(lp)
    y_span = lp.yValueAxis.valueMax - lp.yValueAxis.valueMin
    for limit in (lo, hi):
        if limit is not None:
            y = lp.y + (limit - lp.yValueAxis.valueMin) / y_span * lp.height
            d.add(Line(lp.x, y, lp.x + lp.width, y, strokeColor=colors.HexColor("#c0392b"), strokeWidth=0.6,
                       strokeDashArray=[3, 2]))
    first = datetime.fromtimestamp(t_start, tz)
    d.add(String(lp.x, 2, f"Time ({tz.key}) from {first:%Y-%m-%d %H:%M}; dashed red = limits; "
                          "breaks and empty stretches = no data (not interpolated)", fontSize=6.5))
    d.add(String(4, height - 10, chart["unit"], fontSize=7))
    x = lp.x + 300
    for i, label in enumerate(chart["series"]):
        d.add(Line(x, height - 8, x + 12, height - 8, strokeColor=SERIES_COLORS[i % len(SERIES_COLORS)],
                   strokeWidth=1.5))
        d.add(String(x + 15, height - 10, label, fontSize=7))
        x += 15 + 6 * len(label) + 12
    return d


WIDE_COLUMNS = {"previous": 3.2, "new": 3.2, "root_cause": 2.2, "warnings": 2.2, "location": 2.0, "label": 1.4,
                "reason": 1.8, "name": 1.5, "action": 1.7, "entity": 1.3}
KIND_WEIGHT = {"datetime": 1.45, "number": 0.85, "bool": 0.75, "text": 1.0}


def _column_widths(report: Report, available: float) -> list[float]:
    weights = [WIDE_COLUMNS.get(c.key, KIND_WEIGHT.get(c.kind, 1.0)) for c in report.columns]
    total = sum(weights)
    return [available * w / total for w in weights]


def build_pdf(report: Report) -> bytes:
    buf = io.BytesIO()
    page = landscape(A4)
    tz = ZoneInfo(report.timezone)
    generated_local = report.generated_at.astimezone(tz)

    def on_page(canvas, doc):  # type: ignore[no-untyped-def]
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#555555"))
        canvas.drawString(12 * mm, 8 * mm, f"ColdChain Guardian - {report.title} - generated "
                                           f"{generated_local:%Y-%m-%d %H:%M:%S} {report.timezone}")
        canvas.drawRightString(page[0] - 12 * mm, 8 * mm, f"Page {doc.page}")
        if report.contains_simulated:
            canvas.setFillColor(colors.HexColor("#b45309"))
            canvas.setFont("Helvetica-Bold", 8)
            canvas.drawRightString(page[0] - 12 * mm, page[1] - 8 * mm, "CONTAINS SIMULATED DATA")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=report.title, author="ColdChain Guardian")
    st = _styles()
    story: list[Any] = [Paragraph(_esc(report.title), st["title"])]
    meta = [
        ("Generated", format_generated(report)),
        ("Generated by", report.generated_by),
        ("Timezone", report.timezone),
        ("Filters", ", ".join(f"{k}={v}" for k, v in report.filters.items() if v is not None) or "none"),
        *report.summary,
    ]
    meta_table = Table([[Paragraph(f"<b>{_esc(k)}</b>", st["meta"]), Paragraph(_esc(v), st["meta"])]
                        for k, v in meta], colWidths=[40 * mm, page[0] - 24 * mm - 40 * mm])
    meta_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                    ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#dddddd"))]))
    story += [meta_table, Spacer(1, 3 * mm)]
    for note in report.notes:
        story.append(Paragraph(_esc(note), st["note"]))
    chart = _chart(report, page[0] - 24 * mm)
    if chart is not None:
        story += [Paragraph("Chart", st["h2"]), chart]

    story.append(Paragraph(f"Data ({len(report.rows)} row{'s' if len(report.rows) != 1 else ''})", st["h2"]))
    rows = report.rows[:PDF_MAX_ROWS]
    if len(report.rows) > PDF_MAX_ROWS:
        story.append(Paragraph(f"Only the first {PDF_MAX_ROWS} rows are printed; export CSV for the complete "
                               f"data set ({len(report.rows)} rows).", st["note"]))
    if not rows:
        story.append(Paragraph("No data for the selected filters.", st["meta"]))
    else:
        table = [[Paragraph(_esc(c.header), st["head"]) for c in report.columns]]
        for row in rows:
            table.append([Paragraph(_esc(row.get(c.key)), st["cell"]) for c in report.columns])
        t = LongTable(table, repeatRows=1, colWidths=_column_widths(report, page[0] - 24 * mm))
        style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
                 ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cccccc")),
                 ("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f6f9")])]
        status_col = next((i for i, c in enumerate(report.columns) if c.key == "status"), None)
        if status_col is not None:
            for r, row in enumerate(rows, start=1):
                if row.get("status") in ("high", "low"):
                    style.append(("TEXTCOLOR", (0, r), (-1, r), colors.HexColor("#b91c1c")))
        t.setStyle(TableStyle(style))
        story.append(t)
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
