from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "ITIRF_Problem_Solution_Architecture.pptx"

INK = RGBColor(23, 33, 43)
MUTED = RGBColor(86, 101, 115)
WHITE = RGBColor(255, 255, 255)
CANVAS = RGBColor(234, 241, 245)
TEAL = RGBColor(8, 127, 112)
TEAL_SOFT = RGBColor(228, 245, 241)
BLUE = RGBColor(23, 105, 170)
BLUE_SOFT = RGBColor(232, 242, 251)
CORAL = RGBColor(196, 79, 79)
CORAL_SOFT = RGBColor(255, 240, 237)
GOLD = RGBColor(169, 109, 8)
GOLD_SOFT = RGBColor(255, 246, 217)
LINE = RGBColor(203, 214, 221)

TITLE_FONT = "Aptos Display"
BODY_FONT = "Aptos"


def add_text(
    slide,
    text: str,
    x: float,
    y: float,
    width: float,
    height: float,
    *,
    size: int = 18,
    color: RGBColor = INK,
    bold: bool = False,
    font: str = BODY_FONT,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    vertical: MSO_ANCHOR = MSO_ANCHOR.TOP,
):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(width), Inches(height))
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(0.02)
    frame.margin_top = frame.margin_bottom = Inches(0.02)
    frame.vertical_anchor = vertical
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    paragraph.space_after = Pt(0)
    run = paragraph.add_run()
    run.text = text
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return box


def add_rect(
    slide,
    x: float,
    y: float,
    width: float,
    height: float,
    fill: RGBColor,
    *,
    border: RGBColor | None = None,
    radius: bool = False,
):
    shape_type = MSO_AUTO_SHAPE_TYPE.ROUNDED_RECTANGLE if radius else MSO_AUTO_SHAPE_TYPE.RECTANGLE
    shape = slide.shapes.add_shape(
        shape_type, Inches(x), Inches(y), Inches(width), Inches(height)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.color.rgb = border or fill
    if radius:
        shape.adjustments[0] = 0.08
    return shape


def add_label(
    slide,
    text: str,
    x: float,
    y: float,
    width: float,
    height: float,
    fill: RGBColor,
    color: RGBColor = WHITE,
    *,
    size: int = 15,
):
    shape = add_rect(slide, x, y, width, height, fill, radius=True)
    frame = shape.text_frame
    frame.clear()
    frame.margin_left = frame.margin_right = Inches(0.1)
    frame.margin_top = frame.margin_bottom = Inches(0.02)
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.CENTER
    run = paragraph.add_run()
    run.text = text
    run.font.name = BODY_FONT
    run.font.size = Pt(size)
    run.font.bold = True
    run.font.color.rgb = color
    return shape


def add_header(slide, number: str, section: str, title: str, subtitle: str) -> None:
    add_rect(slide, 0, 0, 13.333, 0.1, TEAL)
    add_rect(slide, 3.7, 0, 3.65, 0.1, BLUE)
    add_rect(slide, 7.35, 0, 3.0, 0.1, CORAL)
    add_rect(slide, 10.35, 0, 2.983, 0.1, GOLD)
    add_text(slide, number, 0.55, 0.42, 0.45, 0.35, size=13, color=TEAL, bold=True)
    add_text(slide, section.upper(), 1.0, 0.42, 2.6, 0.35, size=13, color=MUTED, bold=True)
    add_text(slide, title, 0.55, 0.9, 12.2, 0.6, size=29, color=INK, bold=True, font=TITLE_FONT)
    add_text(slide, subtitle, 0.57, 1.57, 11.9, 0.45, size=15, color=MUTED)


def add_footer(slide, number: int) -> None:
    add_text(slide, "INTELLIGENT TEST INTENT RESOLUTION FRAMEWORK", 0.57, 7.15, 5.6, 0.2, size=8, color=MUTED, bold=True)
    add_text(slide, f"{number} / 4", 12.15, 7.13, 0.6, 0.2, size=8, color=MUTED, bold=True, align=PP_ALIGN.RIGHT)


def add_chevron(slide, x: float, y: float, color: RGBColor) -> None:
    shape = slide.shapes.add_shape(
        MSO_AUTO_SHAPE_TYPE.CHEVRON, Inches(x), Inches(y), Inches(0.35), Inches(0.5)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.color.rgb = color


def problem_slide(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = WHITE
    add_header(
        slide,
        "01",
        "Problem",
        "QE teams are converting manual tests into automation scripts",
        "Project teams translate established test cases into executable automation across different client contexts.",
    )

    add_rect(slide, 0.55, 2.25, 3.15, 3.95, INK, radius=True)
    add_text(slide, "CURRENT\nFLOW", 0.86, 2.68, 2.55, 1.05, size=28, color=WHITE, bold=True, font=TITLE_FONT)
    add_text(slide, "Different clients", 0.88, 3.9, 2.4, 0.32, size=15, color=RGBColor(174, 224, 216), bold=True)
    add_text(slide, "Manual test cases", 0.88, 4.55, 2.15, 0.33, size=16, color=WHITE)
    add_text(slide, "Automation scripts", 0.88, 5.38, 2.15, 0.33, size=16, color=WHITE)
    add_chevron(slide, 2.85, 4.47, TEAL)

    cards = (
        ("01", "Conversion workflow", "Teams convert manual test cases into executable automation scripts.", TEAL, TEAL_SOFT),
        ("02", "Unresolved inputs", "Inconsistent prose, domain terminology and missing information may reach automation generation.", BLUE, BLUE_SOFT),
        ("03", "Intent alignment", "A generated script can be syntactically valid while still requiring confirmation of the intended business behavior.", CORAL, CORAL_SOFT),
    )
    for index, (number, title, body, accent, soft) in enumerate(cards):
        y = 2.25 + index * 1.33
        add_rect(slide, 4.05, y, 8.7, 1.08, soft, border=accent, radius=True)
        add_label(slide, number, 4.3, y + 0.27, 0.55, 0.55, accent, size=13)
        add_text(slide, title, 5.12, y + 0.18, 2.25, 0.3, size=17, color=accent, bold=True)
        add_text(slide, body, 7.25, y + 0.17, 5.1, 0.6, size=13, color=INK)

    add_rect(slide, 4.05, 6.35, 8.7, 0.48, GOLD_SOFT, border=GOLD, radius=True)
    add_text(slide, "Playwright 1.56+ supports script generation; a complementary intent layer establishes correctness, completeness and business alignment.", 4.28, 6.43, 8.2, 0.28, size=11, color=GOLD, bold=True, align=PP_ALIGN.CENTER)
    add_footer(slide, 1)


def solution_slide(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = WHITE
    add_header(
        slide,
        "02",
        "Solution",
        "Resolve and govern intent before generating automation",
        "ITIRF accepts traditional test cases and free-form prose across multiple client contexts.",
    )

    add_label(slide, "TEST CASE INPUT", 0.58, 3.36, 2.05, 0.58, INK, size=13)
    add_chevron(slide, 2.83, 3.4, TEAL)

    add_rect(slide, 3.35, 2.25, 6.35, 3.55, TEAL_SOFT, border=TEAL, radius=True)
    add_text(slide, "ITIRF", 3.72, 2.58, 1.25, 0.42, size=25, color=TEAL, bold=True, font=TITLE_FONT)
    add_text(slide, "Governed pre-generation layer", 5.08, 2.63, 3.8, 0.32, size=15, color=INK, bold=True)

    capabilities = (
        ("MAP", "AI maps structured cases or prose to private ontology", BLUE),
        ("VALIDATE", "Deterministic signature checks + safe fallback", TEAL),
        ("GOVERN", "Confidence, ambiguity, policy and review gates", GOLD),
        ("LEARN", "Approved SME feedback adds governed aliases", CORAL),
    )
    for index, (verb, detail, accent) in enumerate(capabilities):
        y = 3.27 + index * 0.57
        add_label(slide, verb, 3.75, y, 1.35, 0.38, accent, size=10)
        add_text(slide, detail, 5.32, y + 0.05, 3.95, 0.23, size=12, color=INK)

    add_chevron(slide, 9.92, 3.4, TEAL)
    add_rect(slide, 10.45, 2.73, 2.3, 1.82, BLUE_SOFT, border=BLUE, radius=True)
    add_text(slide, "ONE", 10.75, 2.99, 1.7, 0.3, size=12, color=BLUE, bold=True, align=PP_ALIGN.CENTER)
    add_text(slide, "Structured-intent\nJSON", 10.7, 3.37, 1.8, 0.65, size=18, color=INK, bold=True, align=PP_ALIGN.CENTER, vertical=MSO_ANCHOR.MIDDLE)

    add_rect(slide, 0.58, 6.18, 12.17, 0.62, INK, radius=True)
    add_text(slide, "OUTCOME", 0.86, 6.37, 0.85, 0.2, size=10, color=RGBColor(174, 224, 216), bold=True)
    add_text(slide, "One reusable framework. Private client knowledge. Fewer SME interventions. Stable downstream contract.", 1.78, 6.32, 10.4, 0.27, size=13, color=WHITE, bold=True, align=PP_ALIGN.CENTER)
    add_footer(slide, 2)


def high_level_architecture_slide(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = WHITE
    add_header(
        slide,
        "03",
        "High-level architecture",
        "Governed intent between manual tests and script agents",
        "AI interprets meaning; deterministic controls decide whether it is automation-ready.",
    )

    nodes = (
        (0.55, "Test case input\nstructured or prose", INK, WHITE),
        (3.1, "ITIRF AI\nsemantic mapping", BLUE, WHITE),
        (5.65, "ITIRF governance\n+ SME review", TEAL, WHITE),
        (8.2, "Structured-intent\nJSON", GOLD, WHITE),
        (10.75, "Future Playwright\n1.56+ agent", CORAL, WHITE),
    )
    for index, (x, text, fill, color) in enumerate(nodes):
        add_rect(slide, x, 2.55, 2.03, 1.05, fill, radius=True)
        add_text(slide, text, x + 0.12, 2.73, 1.79, 0.65, size=13, color=color, bold=True, align=PP_ALIGN.CENTER, vertical=MSO_ANCHOR.MIDDLE)
        if index < len(nodes) - 1:
            add_chevron(slide, x + 2.14, 2.82, LINE)

    add_rect(slide, 0.75, 4.18, 3.72, 1.12, BLUE_SOFT, border=BLUE, radius=True)
    add_text(slide, "Private business ontology", 1.01, 4.42, 3.2, 0.26, size=15, color=BLUE, bold=True, align=PP_ALIGN.CENTER)
    add_text(slide, "domains  |  journeys  |  examples  |  aliases", 0.96, 4.82, 3.3, 0.2, size=10, color=INK, align=PP_ALIGN.CENTER)

    add_rect(slide, 8.86, 4.18, 3.72, 1.12, CORAL_SOFT, border=CORAL, radius=True)
    add_text(slide, "Authenticated SME review", 9.12, 4.42, 3.2, 0.26, size=15, color=CORAL, bold=True, align=PP_ALIGN.CENTER)
    add_text(slide, "approve  |  correct  |  governed feedback", 9.03, 4.82, 3.38, 0.2, size=10, color=INK, align=PP_ALIGN.CENTER)

    add_rect(slide, 0.55, 5.75, 12.23, 0.72, CANVAS, border=LINE, radius=True)
    controls = (
        ("Exact-version packs", BLUE),
        ("Allowed-value validation", TEAL),
        ("Confidence + review gates", GOLD),
        ("Client-isolated evidence", CORAL),
    )
    for index, (text, color) in enumerate(controls):
        x = 0.84 + index * 3.0
        add_label(slide, text, x, 5.93, 2.55, 0.38, color, size=10)

    add_text(slide, "The downstream generator receives approved structured intent, not unresolved prose.", 1.32, 6.67, 10.7, 0.26, size=12, color=MUTED, bold=True, align=PP_ALIGN.CENTER)
    add_footer(slide, 3)


def low_level_architecture_slide(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = WHITE
    add_header(
        slide,
        "04",
        "Low-level architecture",
        "Private ontology constrains AI; deterministic controls govern",
        "Exact-version configuration and client-bound storage make every decision reproducible.",
    )

    stages = (
        (0.55, "1", "INPUT", "Traditional case\nor free-form prose", INK),
        (3.05, "2", "AI MAP", "Domain first, then\njourney + signature", BLUE),
        (5.55, "3", "KERNEL", "Canonicalize, rank,\nambiguity + confidence", TEAL),
        (8.05, "4", "POLICY", "Pass, warning,\nreview or failure", GOLD),
        (10.55, "5", "OUTPUT", "Structured-intent\nJSON + steps", CORAL),
    )
    for index, (x, number, label, detail, accent) in enumerate(stages):
        add_rect(slide, x, 2.35, 2.12, 1.48, WHITE, border=accent, radius=True)
        add_label(slide, number, x + 0.16, 2.52, 0.38, 0.38, accent, size=10)
        add_text(slide, label, x + 0.66, 2.51, 1.25, 0.25, size=11, color=accent, bold=True)
        add_text(slide, detail, x + 0.16, 3.02, 1.8, 0.52, size=12, color=INK, bold=True, align=PP_ALIGN.CENTER)
        if index < len(stages) - 1:
            add_chevron(slide, x + 2.16, 2.82, LINE)

    add_rect(slide, 0.55, 4.28, 4.0, 1.25, BLUE_SOFT, border=BLUE, radius=True)
    add_text(slide, "PRIVATE DOMAIN PACKS", 0.82, 4.52, 3.45, 0.25, size=13, color=BLUE, bold=True, align=PP_ALIGN.CENTER)
    add_text(slide, "domains  |  journeys  |  aliases  |  examples  |  step templates", 0.82, 4.93, 3.45, 0.28, size=10, color=INK, align=PP_ALIGN.CENTER)

    add_rect(slide, 4.68, 4.28, 4.0, 1.25, CORAL_SOFT, border=CORAL, radius=True)
    add_text(slide, "REVIEW + FEEDBACK", 4.95, 4.52, 3.45, 0.25, size=13, color=CORAL, bold=True, align=PP_ALIGN.CENTER)
    add_text(slide, "approve  |  correct  |  re-resolve  |  governed semantic aliases", 4.95, 4.93, 3.45, 0.28, size=10, color=INK, align=PP_ALIGN.CENTER)

    add_rect(slide, 8.81, 4.28, 3.97, 1.25, TEAL_SOFT, border=TEAL, radius=True)
    add_text(slide, "CLIENT-ISOLATED RUNTIME", 9.08, 4.52, 3.43, 0.25, size=13, color=TEAL, bold=True, align=PP_ALIGN.CENTER)
    add_text(slide, "OIDC roles  |  configuration digest  |  audit  |  artifacts", 9.08, 4.93, 3.43, 0.28, size=10, color=INK, align=PP_ALIGN.CENTER)

    add_rect(slide, 0.55, 5.88, 12.23, 0.62, INK, radius=True)
    add_text(slide, "SAFE FALLBACK", 0.86, 6.07, 1.15, 0.2, size=10, color=RGBColor(174, 224, 216), bold=True)
    add_text(slide, "AI-primary result is retained when governed; deterministic extraction is invoked only for weak or failed AI results.", 2.08, 6.02, 10.15, 0.27, size=12, color=WHITE, bold=True, align=PP_ALIGN.CENTER)
    add_footer(slide, 4)


def main() -> None:
    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)
    presentation.core_properties.title = "ITIRF: Problem, Solution, High-Level and Low-Level Architecture"
    presentation.core_properties.subject = "Executive overview of the Intelligent Test Intent Resolution Framework"
    presentation.core_properties.author = "IntentMaker"
    presentation.core_properties.keywords = "ITIRF, QE, Playwright, structured intent, test automation"
    problem_slide(presentation)
    solution_slide(presentation)
    high_level_architecture_slide(presentation)
    low_level_architecture_slide(presentation)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    main()