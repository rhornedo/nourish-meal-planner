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

from ..models import DietPlan, MealGroup, PatientGuidance, PlannedMeal
from .nutrition import option_calories, planned_meals_calories, summarize_calories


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


def _pdf_calorie_label(summary) -> str:
    if not summary.item_count:
        return "No calories planned"
    if summary.unverified_items:
        if summary.known_kcal:
            return f"At least {summary.known_kcal:.0f} kcal; {summary.unverified_items} item(s) need verification"
        return f"Calories need verification for {summary.unverified_items} item(s)"
    return f"Estimated {summary.known_kcal:.0f} kcal"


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
    overview = _plan_overview(plan, styles, doc.width)
    if overview:
        story.extend([overview, Spacer(1, 4 * mm)])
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
        day_label = f"{day:%A, %B %d}"
        if day_meals:
            day_label += f" | {_pdf_calorie_label(planned_meals_calories(day_meals))}"
        elements = [Paragraph(day_label, styles["day"])]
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
                Paragraph(f"{meal.meal_type.upper()} | {_pdf_calorie_label(summarize_calories(meal.items))}", styles["white"]),
                Paragraph("FOODS", styles["white"]),
                Paragraph("EXACT AMOUNT", styles["white"]),
            ]]
            for group_name, items in grouped.items():
                foods = ", ".join(
                    f"{_portion(item.portion)} {item.option_name}" for item in items
                )
                amounts = ", ".join(
                    f"{_quantity(item.quantity)} {item.unit}"
                    + (f" ({item.calories_kcal:.0f} kcal)" if item.calories_kcal is not None else " (calories to verify)")
                    for item in items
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


def _split_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "SplitTitle", parent=base["Title"], fontName="Helvetica-Bold",
            fontSize=24, leading=29, textColor=INK, alignment=TA_LEFT, spaceAfter=4,
        ),
        "subtitle": ParagraphStyle(
            "SplitSubtitle", parent=base["Normal"], fontSize=10, leading=14,
            textColor=MUTED, spaceAfter=12,
        ),
        "section": ParagraphStyle(
            "SplitSection", parent=base["Heading2"], fontName="Helvetica-Bold",
            fontSize=15, leading=19, textColor=INK, spaceBefore=10, spaceAfter=7,
        ),
        "day": ParagraphStyle(
            "SplitDay", parent=base["Heading3"], fontName="Helvetica-Bold",
            fontSize=11, leading=14, textColor=INDIGO, spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "SplitBody", parent=base["BodyText"], fontSize=8.5, leading=11,
            textColor=INK,
        ),
        "small": ParagraphStyle(
            "SplitSmall", parent=base["BodyText"], fontSize=7.5, leading=10,
            textColor=MUTED,
        ),
        "white": ParagraphStyle(
            "SplitWhite", parent=base["BodyText"], fontName="Helvetica-Bold",
            fontSize=8.5, leading=11, textColor=colors.white, alignment=TA_CENTER,
        ),
    }


def _plan_overview(plan: DietPlan, styles: dict[str, ParagraphStyle], width: float):
    details = []
    if plan.energy_kcal:
        details.append(f"{plan.energy_kcal:g} kcal")
    if plan.protein_g_per_kg:
        details.append(f"{plan.protein_g_per_kg:g} g/kg protein")
    if plan.plan_note:
        details.append(plan.plan_note)
    if not details:
        return None
    table = Table([[_paragraph(" | ".join(details), styles["body"])]], colWidths=[width])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("BOX", (0, 0), (-1, -1), 0.7, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return table


def _render_split_document(
    plan: DietPlan,
    title: str,
    subtitle: str,
    elements: list,
) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=20 * mm,
        bottomMargin=18 * mm,
        title=f"{plan.patient_name} - {title}",
        author="Nourish Plan",
    )
    styles = _split_styles()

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
        canvas.drawString(16 * mm, 10 * mm, f"Prepared for {plan.patient_name}")
        canvas.drawRightString(width - 16 * mm, 10 * mm, f"Page {document.page}")
        canvas.restoreState()

    story = [
        Paragraph(escape(title), styles["title"]),
        Paragraph(f"{escape(plan.patient_name)} | {escape(subtitle)}", styles["subtitle"]),
    ]
    overview = _plan_overview(plan, styles, doc.width)
    if overview:
        story.extend([overview, Spacer(1, 4 * mm)])
    story.extend(elements)
    story.extend([
        Spacer(1, 7 * mm),
        Paragraph(
            "Follow the quantities and guidance assigned by your qualified care professional.",
            styles["small"],
        ),
    ])
    doc.build(story, onFirstPage=header_footer, onLaterPages=header_footer)
    return buffer.getvalue()


def _meal_formula(groups: list[MealGroup]) -> str:
    required = [group.name for group in groups if group.required]
    optional = [group.name for group in groups if not group.required]
    text = " + ".join(required) if required else "No required groups"
    if optional:
        text += " + " + " / ".join(optional) + " (optional)"
    return text


def build_meals_pdf(plan: DietPlan, start: date, meals: list[PlannedMeal]) -> bytes:
    """Create a focused weekly meals document without groceries or guidance."""
    styles = _split_styles()
    elements = [Paragraph("Planned meals", styles["section"])]
    meal_order = {"breakfast": 0, "lunch": 1, "dinner": 2}
    for offset in range(7):
        day = start + timedelta(days=offset)
        day_meals = sorted(
            [meal for meal in meals if meal.planned_date == day],
            key=lambda meal: meal_order.get(meal.meal_type, 99),
        )
        day_label = f"{day:%A, %B %d}"
        if day_meals:
            day_label += f" | {_pdf_calorie_label(planned_meals_calories(day_meals))}"
        block = [Paragraph(day_label, styles["day"])]
        if not day_meals:
            block.append(Paragraph("No meals planned.", styles["small"]))
        for meal in day_meals:
            rows = [[
                Paragraph(f"{meal.meal_type.upper()} | {_pdf_calorie_label(summarize_calories(meal.items))}", styles["white"]),
                Paragraph("FOOD", styles["white"]),
                Paragraph("EXACT AMOUNT", styles["white"]),
            ]]
            for group_name, items in _grouped_saved_items(meal):
                rows.append([
                    _paragraph(group_name, styles["body"]),
                    _paragraph(", ".join(
                        f"{_portion(item.portion)} {item.option_name}" for item in items
                    ), styles["body"]),
                    _paragraph(", ".join(
                        f"{_quantity(item.quantity)} {item.unit}"
                        + (f" ({item.calories_kcal:.0f} kcal)" if item.calories_kcal is not None else " (calories to verify)")
                        for item in items
                    ), styles["body"]),
                ])
            table = Table(rows, colWidths=[34 * mm, 93 * mm, 49 * mm], repeatRows=1)
            table.setStyle(_standard_table_style(INDIGO))
            block.extend([table, Spacer(1, 2.5 * mm)])
        elements.extend([KeepTogether(block), Spacer(1, 3 * mm)])
    return _render_split_document(
        plan,
        "Your planned meals",
        f"{start:%B %d, %Y} - {(start + timedelta(days=6)):%B %d, %Y}",
        elements,
    )


def _grouped_saved_items(meal: PlannedMeal) -> list[tuple[str, list]]:
    grouped: list[tuple[str, list]] = []
    by_name: dict[str, list] = {}
    for item in meal.items:
        if item.group_name not in by_name:
            by_name[item.group_name] = []
            grouped.append((item.group_name, by_name[item.group_name]))
        by_name[item.group_name].append(item)
    return grouped


def _standard_table_style(header_color=INDIGO) -> TableStyle:
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), header_color),
        ("BOX", (0, 0), (-1, -1), 0.7, LINE),
        ("INNERGRID", (0, 1), (-1, -1), 0.4, LINE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ])


def build_formula_pdf(plan: DietPlan, groups: list[MealGroup]) -> bytes:
    """Create the patient's complete formula and approved food-options document."""
    styles = _split_styles()
    elements = [
        Paragraph("How to use your formula", styles["section"]),
        Paragraph(
            "Choose one full approved option from every required group. For a mixed recipe, fractions within a group must total exactly one full equivalent. Optional groups may be omitted or used at their full prescribed amount.",
            styles["body"],
        ),
        Spacer(1, 3 * mm),
    ]
    by_meal: dict[str, list[MealGroup]] = defaultdict(list)
    for group in groups:
        by_meal[group.meal_type].append(group)
    for meal_type in ("breakfast", "lunch", "dinner"):
        meal_groups = sorted(by_meal.get(meal_type, []), key=lambda group: group.sort_order)
        if not meal_groups:
            continue
        elements.extend([
            Paragraph(meal_type.title(), styles["section"]),
            _paragraph(f"Formula: {_meal_formula(meal_groups)}", styles["day"]),
        ])
        for group in meal_groups:
            rows = [[
                Paragraph(group.name.upper(), styles["white"]),
                Paragraph("APPROVED OPTION", styles["white"]),
                Paragraph("FULL AMOUNT", styles["white"]),
            ]]
            for option in group.options:
                rows.append([
                    _paragraph("Required" if group.required else "Optional", styles["body"]),
                    _paragraph(option.name, styles["body"]),
                    _paragraph(
                        f"{_quantity(option.quantity)} {option.unit} | "
                        + (f"Est. {option_calories(option):.0f} kcal" if option_calories(option) is not None else "Calories to verify"),
                        styles["body"],
                    ),
                ])
            table = Table(rows, colWidths=[34 * mm, 93 * mm, 49 * mm], repeatRows=1)
            table.setStyle(_standard_table_style(TEAL if not group.required else INDIGO))
            elements.extend([table, Spacer(1, 3 * mm)])
    return _render_split_document(
        plan, "Diet formula and food options", "Exact approved groups and quantities", elements
    )


def build_guidance_pdf(plan: DietPlan, guidance: list[PatientGuidance]) -> bytes:
    """Create a dedicated exercises, advice, and reminders document."""
    styles = _split_styles()
    elements = []
    for category, title in (("exercise", "Exercise plan"), ("advice", "Advice and reminders")):
        elements.append(Paragraph(title, styles["section"]))
        items = [item for item in guidance if item.category == category]
        if not items:
            elements.append(Paragraph("Nothing assigned yet.", styles["subtitle"]))
            continue
        rows = [[
            Paragraph("ITEM", styles["white"]),
            Paragraph("DETAILS", styles["white"]),
        ]]
        for item in items:
            heading = item.title + (f" - {item.schedule}" if item.schedule else "")
            rows.append([
                _paragraph(heading, styles["body"]),
                _paragraph(item.details or "No additional notes.", styles["small"]),
            ])
        table = Table(rows, colWidths=[57 * mm, 119 * mm], repeatRows=1)
        table.setStyle(_standard_table_style(TEAL if category == "exercise" else INDIGO))
        elements.extend([table, Spacer(1, 4 * mm)])
    return _render_split_document(
        plan, "Exercise, advice, and reminders", "Your non-meal care instructions", elements
    )


def build_grocery_pdf(
    plan: DietPlan, start: date, groceries: list[dict[str, str | float]]
) -> bytes:
    """Create a clean shopping-only document for the selected week."""
    styles = _split_styles()
    elements = [Paragraph("Exact weekly totals", styles["section"])]
    if not groceries:
        elements.append(Paragraph("No grocery items yet. Plan meals first.", styles["subtitle"]))
    else:
        rows = [[
            Paragraph("CHECK", styles["white"]),
            Paragraph("INGREDIENT", styles["white"]),
            Paragraph("WEEKLY TOTAL", styles["white"]),
        ]]
        for row in groceries:
            rows.append([
                Paragraph("[ ]", styles["body"]),
                _paragraph(str(row["ingredient"]), styles["body"]),
                _paragraph(f"{_quantity(float(row['quantity']))} {row['unit']}", styles["body"]),
            ])
        table = Table(rows, colWidths=[18 * mm, 102 * mm, 56 * mm], repeatRows=1)
        table.setStyle(_standard_table_style(TEAL))
        elements.append(table)
    return _render_split_document(
        plan,
        "Grocery list",
        f"{start:%B %d, %Y} - {(start + timedelta(days=6)):%B %d, %Y}",
        elements,
    )
