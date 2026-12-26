"""
The report email, in the look of the dashboard: grey ground, white panels,
light type, and the 3D form lit in the colour of the current AQI category.

Mail clients ignore most modern CSS, so this is built from nested tables with
inline styles only. The plain-text version carries the same information.
"""
from html import escape
from pathlib import Path

from ..thresholds import get_aqi_category
from .report_style import (
    ASSETS, BRAND, GROUND, INK, INK_2, LEVELS, NAVY, NO_LIMIT, PANEL, STATUSES, TILE, VIOLET,
    date_and_time, hour, number, summarise,
)

IMAGE_CID = "airsensepro-air"
LOGO_CID = "airsensepro-logo"
FONT = "font-family:Onest,'Segoe UI','Helvetica Neue',Helvetica,Arial,sans-serif;"


def _panel(content: str, background: str = PANEL, radius: int = 8, padding: str = "28px 28px 20px") -> str:
    return (
        f'<tr><td style="padding:0 0 16px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td bgcolor="{background}" class="pad" style="background-color:{background};border-radius:{radius}px;padding:{padding};">'
        f"{content}</td></tr></table></td></tr>"
    )


def _heading(text: str, color: str = INK) -> str:
    return f'<h2 style="{FONT}margin:0 0 18px;font-size:26px;line-height:32px;font-weight:400;letter-spacing:-0.6px;color:{color};">{text}</h2>'


def _pill(label: str, color: str) -> str:
    return (
        f'<span style="{FONT}font-size:14px;line-height:20px;color:{INK};white-space:nowrap;">'
        f'<span style="color:{color};font-size:16px;">&#9679;</span>&nbsp;{escape(label)}</span>'
    )


def _tiles(items: list[tuple[str, str, str]]) -> str:
    cells = []
    gaps = len(items) - 1
    width = (100 - 2 * gaps) // len(items)
    for i, (label, value, note) in enumerate(items):
        gap = "" if i == 0 else '<td class="gap" width="2%" style="font-size:0;line-height:0;">&nbsp;</td>'
        cells.append(
            f'{gap}<td class="col" valign="top" width="{width}%" bgcolor="{TILE}" style="background-color:{TILE};border-radius:8px;padding:16px 16px 18px;">'
            f'<p style="{FONT}margin:0;font-size:14px;line-height:20px;color:{INK};">{label}</p>'
            f'<p style="{FONT}margin:4px 0;font-size:34px;line-height:40px;letter-spacing:-1.2px;color:{INK};">{value}</p>'
            f'<p style="{FONT}margin:0;font-size:14px;line-height:20px;color:{INK_2};">{note}</p></td>'
        )
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>{"".join(cells)}</tr></table>'


def _readings(limited: list[dict]) -> str:
    rows = []
    for p in limited:
        label, color = STATUSES.get(p["status"], NO_LIMIT)
        unit = "" if p["unit"] == "index" else f" {escape(p['unit'])}"
        line = "" if not rows else "border-top:1px solid #e3e5e9;"
        cell = f"{FONT}{line}padding:12px 0;font-size:16px;line-height:22px;"
        rows.append(
            f'<tr><td style="{cell}color:{INK};">{escape(p["parameter"])}</td>'
            f'<td style="{cell}color:{INK};">{number(p["value"])}<span style="font-size:14px;color:{INK_2};">{unit}</span></td>'
            f'<td class="hide" style="{cell}font-size:14px;color:{INK_2};">Limit {number(p["guideline_value"])}{unit}</td>'
            f'<td align="right" style="{cell}">{_pill(label, color)}</td></tr>'
        )
    return f'<table width="100%" cellpadding="0" cellspacing="0" border="0">{"".join(rows)}</table>'


def _forecast(s: dict) -> str:
    """24 bars built from table cells, so they show even when images are blocked."""
    top = max(p["predicted_aqi"] for p in s["preds"]) or 1
    bars = []
    for p in s["preds"]:
        category, _ = get_aqi_category(p["predicted_aqi"])
        height = max(4, round(p["predicted_aqi"] / top * 110))
        bars.append(
            f'<td valign="bottom" style="padding:0 1px;font-size:0;line-height:0;">'
            f'<div title="{hour(p["forecast_timestamp"])}, AQI {round(p["predicted_aqi"])}" '
            f'style="height:{height}px;background-color:{LEVELS[category][1]};border-radius:3px 3px 0 0;font-size:0;line-height:0;">&nbsp;</div></td>'
        )
    step = max(1, len(s["preds"]) // 4)
    hours = "".join(
        f'<td width="25%" style="{FONT}padding:8px 0 0 1px;font-size:14px;line-height:20px;color:#b4bccb;">{hour(p["forecast_timestamp"])}</td>'
        for p in s["preds"][::step][:4]
    )
    table = 'role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"'
    return (
        _heading("Next 24 hours", "#ffffff")
        + f'<p style="{FONT}margin:-8px 0 24px;font-size:16px;line-height:24px;color:#ccd2de;">'
        f'{s["forecast_line"]}</p>'
        f'<table {table} style="table-layout:fixed;" height="110"><tr>{"".join(bars)}</tr></table><table {table}><tr>{hours}</tr></table>'
    )


def _advice(items: list[str]) -> str:
    return "".join(
        f'<p style="{FONT}margin:0;padding:12px 0;font-size:17px;line-height:25px;color:{INK};'
        f'{"border-top:1px solid #dfe2e7;" if i else ""}">{escape(text)}</p>'
        for i, text in enumerate(items)
    )


def render_report_email(context: dict, attachment: Path, with_images: bool = True) -> dict:
    """
    context: the dict the report file is built from.
    Returns subject, text, html and the pictures the html refers to, by content id.
    """
    s = summarise(context)
    category = context["category"]
    key, _, tint = LEVELS.get(category, LEVELS["Good"])
    indoor = context.get("indoor", False)
    title, lead, recommendations = s["title"], s["lead"], s["advice"]
    aqi_label, readings_title = s["aqi_label"], s["readings_title"]
    source = f'{context["place"]}, measured {date_and_time(s["measured"])}'
    kind = "PDF" if attachment.suffix == ".pdf" else "Excel"
    images = {IMAGE_CID: ASSETS / "email" / f"air-{key}.jpg", LOGO_CID: ASSETS / "email" / "logo.png"} if with_images else {}

    subject = f'{context["place"]}: AQI {s["aqi"]}, {category}'

    tiles = [
        ("Health score", number(context["health_score"]), escape(f'{context["health_status"]}, out of 100')),
        ("Within limit", str(s["within"]), f'of {len(s["limited"])} readings'),
    ]
    if s["worst"]:
        tiles.append(("Worst hour ahead", str(round(s["worst"]["predicted_aqi"])), f'AQI at {hour(s["worst"]["forecast_timestamp"])}'))

    picture = (
        f'<tr><td style="padding:20px 0 0;"><img src="cid:{IMAGE_CID}" width="600" alt="" '
        f'style="display:block;width:100%;max-width:600px;height:auto;border:0;"></td></tr>'
        if images else '<tr><td style="padding:12px 0;font-size:0;line-height:0;">&nbsp;</td></tr>'
    )
    # A picture file, because Gmail removes SVG drawings from emails
    logo = (
        f'<td valign="middle" style="padding-right:10px;"><img src="cid:{LOGO_CID}" width="34" height="30" alt="" '
        f'style="display:block;border:0;"></td>' if images else ""
    )
    now_tile = (
        f'<tr><td style="padding:0 0 16px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td bgcolor="{tint}" class="pad" style="background-color:{tint};border-radius:8px;padding:20px 28px;">'
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td style="{FONT}font-size:64px;line-height:68px;font-weight:300;letter-spacing:-3px;color:{INK};padding-right:20px;">{s["aqi"]}</td>'
        f'<td style="{FONT}font-size:18px;line-height:24px;color:{INK};">{aqi_label}<br>'
        f'<span style="font-size:15px;">{escape(category)}</span></td></tr></table></td></tr></table></td></tr>'
    )
    notes = "" if not indoor else (
        f'<p style="{FONT}margin:16px 0 0;font-size:14px;line-height:21px;color:{INK_2};">'
        "This device has no particle sensor. Its AQI is worked out from gas readings only.</p>"
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light only">
<meta name="supported-color-schemes" content="light only">
<title>{escape(subject)}</title>
<style>
@media (max-width:620px) {{
  .wrap {{ padding:24px 12px !important; }}
  .pad {{ padding-left:18px !important; padding-right:18px !important; }}
  .title {{ font-size:36px !important; line-height:41px !important; }}
  .lead {{ font-size:23px !important; line-height:30px !important; }}
  .col {{ display:block !important; width:auto !important; margin-bottom:10px !important; }}
  .gap, .hide {{ display:none !important; }}
}}
</style>
</head>
<body style="margin:0;padding:0;background-color:{GROUND};">
<div style="display:none;max-height:0;overflow:hidden;">{escape(lead)} Your {kind} report is attached.</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{GROUND}" style="background-color:{GROUND};">
<tr><td align="center" class="wrap" style="padding:40px 16px;">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px;">
<tr><td><table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
{logo}
<td valign="middle" style="{FONT}font-size:22px;line-height:28px;font-weight:500;letter-spacing:-0.6px;color:{INK};">{BRAND}</td>
</tr></table></td></tr>
<tr><td style="padding:36px 0 0;">
<h1 class="title" style="{FONT}margin:0;font-size:46px;line-height:51px;font-weight:400;letter-spacing:-1.8px;color:{INK};">{escape(title)}</h1>
<p class="lead" style="{FONT}margin:10px 0 0;font-size:28px;line-height:35px;font-weight:300;letter-spacing:-0.8px;color:{INK};">{escape(lead)}</p>
<p style="{FONT}margin:18px 0 0;font-size:15px;line-height:22px;color:#4a5466;">{escape(source)}</p>
</td></tr>
{picture}
{now_tile}
{_panel(_tiles(tiles), padding="20px 20px")}
{_panel(_heading(readings_title) + _readings(s["limited"]) + notes) if s["limited"] else ""}
{_panel(_forecast(s), NAVY, 20) if s["preds"] else ""}
{_panel(_heading("What to do") + _advice(recommendations), TILE) if recommendations else ""}
{_panel(f'<p style="{FONT}margin:0;font-size:18px;line-height:26px;color:#ffffff;">Your full {kind} report is attached</p><p style="{FONT}margin:4px 0 0;font-size:14px;line-height:20px;color:#d9ceff;word-break:break-all;">{escape(attachment.name)}</p>', VIOLET, padding="22px 28px")}
<tr><td style="{FONT}padding:12px 4px 0;font-size:13px;line-height:20px;color:#4a5466;">
You are receiving this because a report was requested for this address on the {BRAND} dashboard. If that was not you, you can ignore it.<br><br>
The health score and advice are for information only and do not replace medical advice.
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""

    lines = [title, lead, "", source, f'{aqi_label}: {s["aqi"]} ({category})']
    lines += [f"{label}: {value} {note}" for label, value, note in
              [("Health score", number(context["health_score"]), f'out of 100 ({context["health_status"]})'),
               ("Within limit", s["within"], f'of {len(s["limited"])} readings')]]
    if s["limited"]:
        lines += ["", readings_title]
        for p in s["limited"]:
            unit = "" if p["unit"] == "index" else f' {p["unit"]}'
            lines.append(f'- {p["parameter"]}: {number(p["value"])}{unit} (limit {number(p["guideline_value"])}{unit}), '
                         f'{STATUSES.get(p["status"], NO_LIMIT)[0].lower()}')
    if s["preds"]:
        lines += ["", "Next 24 hours",
                  s["forecast_line"]]
    if recommendations:
        lines += ["", "What to do", *(f"- {r}" for r in recommendations)]
    lines += ["", f"Your full {kind} report is attached: {attachment.name}", "",
              f"You are receiving this because a report was requested for this address on the {BRAND} dashboard. "
              "If that was not you, you can ignore it.",
              "The health score and advice are for information only and do not replace medical advice."]

    return {"subject": subject, "text": "\n".join(lines), "html": html, "images": images}
