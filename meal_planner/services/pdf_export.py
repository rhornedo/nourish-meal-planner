from collections import defaultdict
from datetime import date, timedelta
from html import escape
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..models import DietPlan, PatientGuidance, PlannedMeal


INDIGO = colors.HexColor("#4F46E5")
TEAL = colors.HexColor("#0F766E")
INK = colors.HexColor("#172033")
MUTED = colors.HexColor("#667085")
LINE = colors.HexColor("#E7E9F2")
PALE = colors.HexColor("#F7F7FF")


def _quantity(value: float) -> str:
    rounded = round(value, 2)
    return f"{rounded:g}"


def _portion(value: float) -> str:
    labels = ((1.0, "Full"), (0.5, "1/2"), (1 / 3, "1/3"), (0.25, "1/4"), (0.2, "1/5"))
    return next((label for number, label in labels if abs(value - number) < 1e-6), f"{value:g}x")


def _paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def build_weekly_plan_pdf(
    plan: DietPlan,
    start: date,
    meals: list[PlannedMeal],
    groceries: list[dict[str, str | float]],
    guidance: list[PatientGuidance],
) -> bytes:
    """Create a polished, static weekly patient plan PDF."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=20 * mm,
        bottomMargin=18 * mm,
        title=f"{plan.patient_name} weekly plan",
        author="Nourish Plan",
    )
    base = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle(
            "NourishTitle", parent=base["Title"], fontName="Helvetica-Bold",
            fontSize=24, leading=29, textColor=INK, alignment=TA_LEFT, spaceAfter=4,
        ),
        "subtitle": ParagraphStyle(
            "NourishSubtitle", parent=base["Normal"], fontSize=10, leading=14,
            textColor=MUTED, spaceAfter=12,
        ),
        "section": ParagraphStyle(
            "NourishSection", parent=base["Heading2"], fontName="Helvetica-Bold",
            fontSize=15, leading=19, textColor=INK, spaceBefore=10, spaceAfter=7,
        ),
        "day": ParagraphStyle(
            "NourishDay", parent=base["Heading3"], fontName="Helvetica-Bold",
            fontSize=11, leading=14, textColor=INDIGO, spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "NourishBody", parent=base["BodyText"], fontSize=8.5, leading=11,
            textColor=INK,
        ),
        "small": ParagraphStyle(
            "NourishSmall", parent=base["BodyText"], fontSize=7.5, leading=10,
            textColor=MUTED,
        ),
        "white": ParagraphStyle(
            "NourishWhite", parent=base["BodyText"], fontName="Helvetica-Bold",
            fontSize=8.5, leading=11, textColor=colors.white, alignment=TA_CENTER,
        ),
    }

    def header_footer(canvas, document) -> None:
        canvas.saveState()
        canvas.resetTransforms()
        width, height = A4
        canvas.setStrokeColor(LINE)
        canvas.line(16 * mm, height - 13 * mm, width - 16 * mm, height - 13 * mm)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(INDIGO)
        canvas.drawString(16 * mm, height - 10 * mm, "NOURISH PLAN")
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(width - 16 * mm, 10 * mm, f"Page {document.page}")
        canvas.drawString(16 * mm, 10 * mm, f"Prepared for {plan.patient_name}")
        canvas.restoreState()

    story = [
        Paragraph("Your weekly nourishment plan", styles["title"]),
        Paragraph(
            f"{escape(plan.patient_name)} | {start:%B %d, %Y} - {(start + timedelta(days=6)):%B %d, %Y}",
            styles["subtitle"],
        ),
    ]
    planned_days = len({meal.planned_date for meal in meals})
    summary = Table(
        [[
            Paragraph(f"<b>{len(meals)}</b><br/>meals planned", styles["body"]),
            Paragraph(f"<b>{planned_days}/7</b><br/>days started", styles["body"]),
            Paragraph(f"<b>{len(groceries)}</b><br/>grocery lines", styles["body"]),
        ]],
        colWidths=[doc.width / 3] * 3,
    )
    summary.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("BOX", (0, 0), (-1, -1), 0.7, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([summary, Spacer(1, 4 * mm), Paragraph("Meals by day", styles["section"])])

    meal_order = {"breakfast": 0, "lunch": 1, "dinner": 2}
    for offset in range(7):
        day = start + timedelta(days=offset)
        day_meals = sorted(
            [meal for meal in meals if meal.planned_date == day],
            key=lambda meal: meal_order.get(meal.meal_type, 99),
        )
        elements = [Paragraph(f"{day:%A, %B %d}", styles["day"])]
        if not day_meals:
            empty = Table([[_paragraph("No meals planned", styles["small"])]], colWidths=[doc.width])
            empty.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FAFAFC")),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            elements.append(empty)
        for meal in day_meals:
            grouped = defaultdict(list)
            for item in meal.items:
                grouped[item.group_name].append(item)
            rows = [[
                Paragraph(meal.meal_type.upper(), styles["white"]),
                Paragraph("FOODS", styles["white"]),
                Paragraph("EXACT AMOUNT", styles["white"]),
            ]]
            for group_name, items in grouped.items():
                foods = ", ".join(
                    f"{_portion(item.portion)} {item.option_name}" for item in items
                )
                amounts = ", ".join(
                    f"{_quantity(item.quantity)} {item.unit}" for item in items
                )
                rows.append([
                    _paragraph(group_name, styles["body"]),
                    _paragraph(foods, styles["body"]),
                    _paragraph(amounts, styles["body"]),
                ])
            table = Table(rows, colWidths=[34 * mm, 93 * mm, 49 * mm], repeatRows=1)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), INDIGO),
                ("BOX", (0, 0), (-1, -1), 0.7, LINE),
                ("INNERGRID", (0, 1), (-1, -1), 0.4, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
            ]))
            elements.extend([table, Spacer(1, 2.5 * mm)])
        story.extend([KeepTogether(elements), Spacer(1, 3 * mm)])

    story.extend([PageBreak(), Paragraph("Grocery list", styles["section"])])
    if groceries:
        grocery_rows = [[
            Paragraph("INGREDIENT", styles["white"]),
            Paragraph("WEEKLY TOTAL", styles["white"]),
        ]]
        for row in groceries:
            grocery_rows.append([
                _paragraph(str(row["ingredient"]), styles["body"]),
                _paragraph(f"{_quantity(float(row['quantity']))} {row['unit']}", styles["body"]),
            ])
        groceries_table = Table(grocery_rows, colWidths=[120 * mm, 56 * mm], repeatRows=1)
        groceries_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), TEAL),
            ("BOX", (0, 0), (-1, -1), 0.7, LINE),
            ("INNERGRID", (0, 1), (-1, -1), 0.4, LINE),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3FAF8")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(groceries_table)
    else:
        story.append(Paragraph("No grocery items yet.", styles["subtitle"]))

    by_category = {
        "exercise": [item for item in guidance if item.category == "exercise"],
        "advice": [item for item in guidance if item.category == "advice"],
    }
    for category, heading in (("exercise", "Exercise guidance"), ("advice", "Advice and reminders")):
        section_elements = [Spacer(1, 5 * mm), Paragraph(heading, styles["section"])]
        items = by_category[category]
        if not items:
            section_elements.append(Paragraph("No items assigned yet.", styles["subtitle"]))
            story.append(KeepTogether(section_elements))
            continue
        rows = []
        for item in items:
            title = item.title + (f" - {item.schedule}" if item.schedule else "")
            rows.append([
                _paragraph(title, styles["body"]),
                _paragraph(item.details or "No additional notes.", styles["small"]),
            ])
        table = Table(rows, colWidths=[57 * mm, 119 * mm])
        table.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.7, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, LINE),
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, PALE]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        section_elements.append(table)
        story.append(KeepTogether(section_elements))

    story.extend([
        Spacer(1, 7 * mm),
        Paragraph(
            "This document summarizes the active patient plan. Follow the quantities and guidance assigned by your qualified care professional.",
            styles["small"],
        ),
    ])
    doc.build(story, onFirstPage=header_footer, onLaterPages=header_footer)
    return buffer.getvalue()
