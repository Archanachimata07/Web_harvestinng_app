"""
Generate presentation diagrams + PowerPoint for the Cloudflare scraper toolkit.
Run: python build_presentation.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent
DIAGRAMS = ROOT / "docs" / "diagrams"
PPTX_PATH = ROOT / "docs" / "Cloudflare_Scraper_Presentation.pptx"

# Palette (clean, presentation-friendly — not purple glow)
BG = (248, 250, 252)
INK = (15, 23, 42)
MUTED = (71, 85, 105)
LINE = (148, 163, 184)
ACCENT = (14, 116, 144)       # teal
ACCENT2 = (180, 83, 9)        # amber
OK = (21, 128, 61)            # green
BAD = (185, 28, 28)           # red
CARD = (255, 255, 255)
CARD_BORDER = (203, 213, 225)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def rounded_rect(draw, xy, radius, fill, outline=None, width=2):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def center_text(draw, box, text, fnt, fill=INK):
    x0, y0, x1, y1 = box
    bbox = draw.textbbox((0, 0), text, font=fnt)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((x0 + x1 - tw) / 2, (y0 + y1 - th) / 2), text, font=fnt, fill=fill)


def draw_arrow(draw, x0, y0, x1, y1, color=LINE, width=3):
    draw.line((x0, y0, x1, y1), fill=color, width=width)
    # simple arrow head
    if abs(x1 - x0) >= abs(y1 - y0):
        # horizontal
        direction = 1 if x1 > x0 else -1
        draw.polygon(
            [
                (x1, y1),
                (x1 - 12 * direction, y1 - 7),
                (x1 - 12 * direction, y1 + 7),
            ],
            fill=color,
        )
    else:
        direction = 1 if y1 > y0 else -1
        draw.polygon(
            [
                (x1, y1),
                (x1 - 7, y1 - 12 * direction),
                (x1 + 7, y1 - 12 * direction),
            ],
            fill=color,
        )


def make_architecture_diagram() -> Path:
    w, h = 1600, 900
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    title_f, body_f, small_f = font(36, True), font(22), font(18)

    d.text((60, 40), "System Architecture", font=title_f, fill=INK)
    d.text((60, 95), "One CLI → three engines → separate outputs", font=body_f, fill=MUTED)

    # CLI box
    rounded_rect(d, (550, 160, 1050, 260), 18, ACCENT, ACCENT)
    center_text(d, (550, 160, 1050, 260), "main.py  /  schedule_run.py", font(26, True), (255, 255, 255))

    # Arrow down
    draw_arrow(d, 800, 270, 800, 330, ACCENT, 4)

    # Shared
    rounded_rect(d, (500, 340, 1100, 430), 16, CARD, CARD_BORDER)
    center_text(d, (500, 340, 1100, 430), "shared/  ·  extract · fallback · rate limit · result", body_f, MUTED)

    draw_arrow(d, 800, 440, 800, 500, ACCENT, 4)

    engines = [
        (80, "cloudscraper", "Light HTTP\nOlder CF challenges", ACCENT),
        (560, "playwright", "Real Chromium\nModern Cloudflare", ACCENT2),
        (1040, "flaresolverr", "Docker browser\nHTML + cookies", OK),
    ]
    for x, name, desc, color in engines:
        rounded_rect(d, (x, 510, x + 480, 700), 18, CARD, color, 4)
        d.text((x + 30, 535), name, font=font(28, True), fill=color)
        for i, line in enumerate(desc.split("\n")):
            d.text((x + 30, 590 + i * 34), line, font=body_f, fill=MUTED)

    # Outputs
    for x, name, color in [(80, "output/cloudscraper/", ACCENT), (560, "output/playwright/", ACCENT2), (1040, "output/flaresolverr/", OK)]:
        draw_arrow(d, x + 240, 710, x + 240, 760, color, 3)
        rounded_rect(d, (x, 770, x + 480, 850), 14, color, color)
        center_text(d, (x, 770, x + 480, 850), name, small_f, (255, 255, 255))

    out = DIAGRAMS / "01_architecture.png"
    img.save(out, "PNG")
    return out


def make_fallback_diagram() -> Path:
    w, h = 1600, 900
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.text((60, 40), "Auto Fallback Flow", font=font(36, True), fill=INK)
    d.text((60, 95), "python main.py auto <url>  — try until one succeeds", font=font(22), fill=MUTED)

    steps = [
        (200, "1. cloudscraper", "Fast attempt", BAD, "Blocked? 403"),
        (600, "2. playwright", "Real browser", ACCENT2, "Still blocked?"),
        (1000, "3. flaresolverr", "Docker browser", OK, "Success 200"),
    ]

    # Start
    rounded_rect(d, (620, 160, 980, 240), 16, ACCENT, ACCENT)
    center_text(d, (620, 160, 980, 240), "URL + auto mode", font(24, True), (255, 255, 255))
    draw_arrow(d, 800, 250, 800, 310, ACCENT, 4)

    y = 330
    for i, (x, title, subtitle, color, note) in enumerate(steps):
        rounded_rect(d, (x, y, x + 360, y + 160), 18, CARD, color, 4)
        d.text((x + 24, y + 28), title, font=font(26, True), fill=color)
        d.text((x + 24, y + 80), subtitle, font=font(20), fill=MUTED)
        d.text((x + 24, y + 115), note, font=font(18, True), fill=MUTED)
        if i < len(steps) - 1:
            draw_arrow(d, x + 370, y + 80, x + 390, y + 80, LINE, 4)

    # Result box
    rounded_rect(d, (400, 580, 1200, 780), 20, CARD, OK, 4)
    d.text((440, 620), "Output (per successful engine)", font=font(26, True), fill=OK)
    d.text((440, 680), "HTML  ·  JSON metadata  ·  CSV structured fields", font=font(22), fill=MUTED)
    d.text((440, 720), "Saved under  output/auto/", font=font(22), fill=MUTED)

    draw_arrow(d, 1180, 500, 1180, 560, OK, 4)

    out = DIAGRAMS / "02_auto_fallback.png"
    img.save(out, "PNG")
    return out


def make_pipeline_diagram() -> Path:
    w, h = 1600, 900
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.text((60, 40), "Data Pipeline", font=font(36, True), fill=INK)
    d.text((60, 95), "From URL list → structured CSV/JSON for analysis or PPT", font=font(22), fill=MUTED)

    boxes = [
        (80, "Input", "URL / urls.txt\n+ engine choice"),
        (400, "Scrape", "Bypass CF\nGet HTML"),
        (720, "Extract", "title · h1 · CTAs\nFAQs · links"),
        (1040, "Export", "HTML · JSON\nCSV · summary"),
        (1360, "Use", "Analysis\nPresentation"),
    ]
    y0, y1 = 320, 520
    for i, (x, title, body) in enumerate(boxes):
        color = [ACCENT, ACCENT2, OK, (67, 56, 202), (15, 23, 42)][i]
        rounded_rect(d, (x, y0, x + 240, y1), 18, CARD, color, 4)
        d.text((x + 20, y0 + 30), title, font=font(26, True), fill=color)
        for j, line in enumerate(body.split("\n")):
            d.text((x + 20, y0 + 95 + j * 32), line, font=font(18), fill=MUTED)
        if i < len(boxes) - 1:
            draw_arrow(d, x + 250, (y0 + y1) // 2, x + 310, (y0 + y1) // 2, LINE, 4)

    # Bottom callouts
    rounded_rect(d, (80, 620, 760, 820), 16, CARD, CARD_BORDER)
    d.text((110, 660), "Rate limits", font=font(24, True), fill=ACCENT)
    d.text((110, 720), "--rpm 6   --min-delay 1   --max-delay 3", font=font(20), fill=MUTED)
    d.text((110, 760), "Keeps scrapes polite & stable", font=font(18), fill=MUTED)

    rounded_rect(d, (840, 620, 1520, 820), 16, CARD, CARD_BORDER)
    d.text((870, 660), "Scheduler", font=font(24, True), fill=ACCENT2)
    d.text((870, 720), "schedule_run.py --every 30m -- ...", font=font(20), fill=MUTED)
    d.text((870, 760), "Repeat scrapes on a timer", font=font(18), fill=MUTED)

    out = DIAGRAMS / "03_pipeline.png"
    img.save(out, "PNG")
    return out


def make_compare_diagram() -> Path:
    w, h = 1600, 900
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.text((60, 40), "Engine Comparison", font=font(36, True), fill=INK)

    headers = ["", "Speed", "Setup", "Modern CF", "Output folder"]
    rows = [
        ["cloudscraper", "Fast", "pip only", "Often fails", "output/cloudscraper/"],
        ["playwright", "Medium", "Chromium", "Strong", "output/playwright/"],
        ["flaresolverr", "Medium", "Docker", "Strong", "output/flaresolverr/"],
        ["auto", "Varies", "All above", "Best chance", "output/auto/"],
    ]

    col_x = [60, 380, 620, 900, 1180]
    y = 150
    for i, htxt in enumerate(headers):
        d.text((col_x[i], y), htxt, font=font(22, True), fill=MUTED)

    d.line((60, 200, 1540, 200), fill=CARD_BORDER, width=2)

    colors = [ACCENT, ACCENT2, OK, (67, 56, 202)]
    for r, row in enumerate(rows):
        yy = 230 + r * 140
        rounded_rect(d, (50, yy - 20, 1550, yy + 100), 14, CARD, colors[r], 3)
        for c, val in enumerate(row):
            fnt = font(22, True) if c == 0 else font(20)
            fill = colors[r] if c == 0 else INK
            d.text((col_x[c], yy + 25), val, font=fnt, fill=fill)

    out = DIAGRAMS / "04_comparison.png"
    img.save(out, "PNG")
    return out


def set_run_rgb(run, rgb: tuple[int, int, int], size: int = 18, bold: bool = False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(*rgb)
    run.font.name = "Segoe UI"


def add_title_slide(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    # background shape
    shape = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor(15, 23, 42)
    shape.line.fill.background()

    accent = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.RECTANGLE, 0, Inches(5.8), prs.slide_width, Inches(1.45))
    accent.fill.solid()
    accent.fill.fore_color.rgb = RGBColor(14, 116, 144)
    accent.line.fill.background()

    box = slide.shapes.add_textbox(Inches(0.7), Inches(2.0), Inches(12), Inches(2))
    tf = box.text_frame
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    run = p.add_run()
    run.text = "Cloudflare Web Scraping Toolkit"
    set_run_rgb(run, (255, 255, 255), 40, True)

    sub = slide.shapes.add_textbox(Inches(0.7), Inches(3.3), Inches(12), Inches(1))
    tf = sub.text_frame
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = "3 engines · auto fallback · structured CSV/JSON · rate limits · scheduler"
    set_run_rgb(run, (203, 213, 225), 18)

    foot = slide.shapes.add_textbox(Inches(0.7), Inches(6.2), Inches(12), Inches(0.6))
    tf = foot.text_frame
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = "How it works · How to use · Where outputs go"
    set_run_rgb(run, (255, 255, 255), 16)


def add_image_slide(prs: Presentation, title: str, image_path: Path, subtitle: str = ""):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(248, 250, 252)
    bg.line.fill.background()

    title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.25), Inches(12), Inches(0.6))
    run = title_box.text_frame.paragraphs[0].add_run()
    run.text = title
    set_run_rgb(run, (15, 23, 42), 28, True)

    if subtitle:
        sub = slide.shapes.add_textbox(Inches(0.5), Inches(0.75), Inches(12), Inches(0.4))
        run = sub.text_frame.paragraphs[0].add_run()
        run.text = subtitle
        set_run_rgb(run, (71, 85, 105), 14)

    # Image area
    slide.shapes.add_picture(str(image_path), Inches(0.35), Inches(1.15), width=Inches(12.6))


def add_bullets_slide(prs: Presentation, title: str, bullets: list[str], note: str = ""):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(248, 250, 252)
    bg.line.fill.background()

    title_box = slide.shapes.add_textbox(Inches(0.6), Inches(0.35), Inches(12), Inches(0.7))
    run = title_box.text_frame.paragraphs[0].add_run()
    run.text = title
    set_run_rgb(run, (15, 23, 42), 28, True)

    body = slide.shapes.add_textbox(Inches(0.8), Inches(1.3), Inches(11.5), Inches(5))
    tf = body.text_frame
    tf.word_wrap = True
    for i, bullet in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = f"•  {bullet}"
        p.level = 0
        p.space_after = Pt(14)
        for run in p.runs:
            set_run_rgb(run, (30, 41, 59), 18)

    if note:
        n = slide.shapes.add_textbox(Inches(0.8), Inches(6.5), Inches(11.5), Inches(0.5))
        run = n.text_frame.paragraphs[0].add_run()
        run.text = note
        set_run_rgb(run, (14, 116, 144), 14, True)


def add_commands_slide(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(248, 250, 252)
    bg.line.fill.background()

    title_box = slide.shapes.add_textbox(Inches(0.6), Inches(0.3), Inches(12), Inches(0.6))
    run = title_box.text_frame.paragraphs[0].add_run()
    run.text = "How to Use — Key Commands"
    set_run_rgb(run, (15, 23, 42), 28, True)

    commands = [
        ("Auto + DoorDash CSV", "python main.py auto https://merchants.doordash.com/ --profile doordash --csv"),
        ("Batch + rate limit", "python main.py auto urls.txt --batch --structured --csv --rpm 6"),
        ("Playwright only", "python main.py playwright <url> --structured --settle-ms 8000"),
        ("FlareSolverr", "docker compose up -d\npython main.py flaresolverr <url> --csv"),
        ("Schedule every 30m", "python schedule_run.py --every 30m -- auto urls.txt --batch --csv --rpm 6"),
    ]

    y = 1.1
    for label, cmd in commands:
        card = slide.shapes.add_shape(
            MSO_AUTO_SHAPE_TYPE.ROUNDED_RECTANGLE,
            Inches(0.55),
            Inches(y),
            Inches(12.2),
            Inches(0.95),
        )
        card.fill.solid()
        card.fill.fore_color.rgb = RGBColor(255, 255, 255)
        card.line.color.rgb = RGBColor(203, 213, 225)

        t = slide.shapes.add_textbox(Inches(0.75), Inches(y + 0.08), Inches(11.8), Inches(0.35))
        run = t.text_frame.paragraphs[0].add_run()
        run.text = label
        set_run_rgb(run, (14, 116, 144), 14, True)

        c = slide.shapes.add_textbox(Inches(0.75), Inches(y + 0.4), Inches(11.8), Inches(0.5))
        tf = c.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        run = p.add_run()
        run.text = cmd.replace("\n", "   |   ")
        set_run_rgb(run, (15, 23, 42), 13)
        y += 1.05


def build_pptx(diagrams: dict[str, Path]) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    add_title_slide(prs)

    add_bullets_slide(
        prs,
        "What We Built",
        [
            "Python toolkit to scrape Cloudflare-protected websites",
            "Three separate engines: cloudscraper, Playwright, FlareSolverr",
            "Auto mode tries engines in order until one succeeds",
            "Structured extraction → JSON + CSV (title, CTAs, FAQs, links)",
            "Batch URLs, rate limits, and optional 30-minute scheduler",
            "Each engine saves to its own output folder",
        ],
        note="Demo target used: https://merchants.doordash.com/",
    )

    add_image_slide(
        prs,
        "Architecture",
        diagrams["architecture"],
        "CLI + shared helpers + 3 engines + isolated outputs",
    )
    add_image_slide(
        prs,
        "Auto Fallback",
        diagrams["fallback"],
        "cloudscraper → Playwright → FlareSolverr",
    )
    add_image_slide(
        prs,
        "Data Pipeline",
        diagrams["pipeline"],
        "Input → Scrape → Extract → Export → Present",
    )
    add_image_slide(
        prs,
        "Engine Comparison",
        diagrams["compare"],
        "When to use which engine",
    )

    add_commands_slide(prs)

    add_bullets_slide(
        prs,
        "Results & Takeaways",
        [
            "example.com → cloudscraper works (fast path)",
            "merchants.doordash.com → cloudscraper blocked; Playwright/FlareSolverr succeed",
            "Auto mode is the safest default for mixed or unknown sites",
            "Outputs live under output/<engine>/ as HTML + JSON + CSV",
            "Docker must be running for FlareSolverr (container on port 8191)",
        ],
        note="Only scrape sites you are allowed to access. Respect ToS & rate limits.",
    )

    DIAGRAMS.mkdir(parents=True, exist_ok=True)
    PPTX_PATH.parent.mkdir(parents=True, exist_ok=True)
    prs.save(PPTX_PATH)
    return PPTX_PATH


def main():
    DIAGRAMS.mkdir(parents=True, exist_ok=True)
    diagrams = {
        "architecture": make_architecture_diagram(),
        "fallback": make_fallback_diagram(),
        "pipeline": make_pipeline_diagram(),
        "compare": make_compare_diagram(),
    }
    pptx = build_pptx(diagrams)
    print("Diagrams:")
    for name, path in diagrams.items():
        print(f"  {name}: {path}")
    print(f"PPTX: {pptx}")


if __name__ == "__main__":
    main()
