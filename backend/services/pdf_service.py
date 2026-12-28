from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def create_seating_pdf(exam_name, exam_date, rooms, placements, institution_name=""):
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=landscape(letter),
        rightMargin=0.45 * inch,
        leftMargin=0.45 * inch,
        topMargin=0.45 * inch,
        bottomMargin=0.5 * inch,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "SeatingTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        spaceAfter=8,
    )
    story = []
    if institution_name:
        story.append(Paragraph(escape(institution_name), styles["Heading2"]))
    story.extend([
        Paragraph("Examination Seating Plan", title_style),
        Paragraph(f"<b>Examination:</b> {escape(exam_name)} &nbsp;&nbsp; "
                  f"<b>Date:</b> {escape(exam_date)}", styles["Normal"]),
        Spacer(1, 12),
    ])

    placements_by_room = {}
    for placement in placements:
        placements_by_room.setdefault(placement["room_id"], []).append(placement)

    for room in rooms:
        story.append(Paragraph(f"<b>Hall:</b> {escape(room['name'])}", styles["Heading2"]))
        rows = [[f"Row {row}"] + [f"Seat {seat}" for seat in range(1, room["columns_count"] + 1)]
                for row in range(1, room["rows"] + 1)]
        for placement in placements_by_room.get(room["id"], []):
            rows[placement["row_number"] - 1][placement["seat_number"]] = (
                f"{escape(placement['roll_number'])}<br/>{escape(placement['name'])}"
            )
        table = Table(rows, repeatRows=0)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9efff")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#aab5c5")),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7f9fc")]),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.extend([table, Spacer(1, 16)])

    story.extend(
        [
            Paragraph(f"Total allocated students: {len(placements)}", styles["Normal"]),
            Spacer(1, 22),
            Paragraph("Invigilator signature: __________________________________________",
                      styles["Normal"]),
        ]
    )
    document.build(story)
    output.seek(0)
    return output
