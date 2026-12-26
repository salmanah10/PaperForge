"""Create downloadable PDF and Word files for a paper (and its answer key)."""
import io
import os
import re
from xml.sax.saxutils import escape

from django.utils.text import slugify

LETTERS = "ABCD"
FALLBACK_REPLACEMENTS = {
    "→": "->", "←": "<-", "≤": "<=", "≥": ">=", "≠": "!=", "≈": "~", "−": "-",
    "–": "-", "—": "-", "“": '"', "”": '"', "‘": "'", "’": "'", "•": "-", "…": "...",
}


# ------------------------------------------------------------------ shared helpers
def file_name(paper, kind, fmt):
    base = slugify(f"{paper.course.name} {paper.title}") or "paper"
    suffix = "-answer-key" if kind == "key" else ""
    return f"{base}{suffix}.{fmt}"


def mcq_answer_text(question):
    """'B. Merge sort' for an MCQ, the plain answer for other types."""
    answer = (question.answer or "").strip()
    if question.qtype == "mcq" and answer[:1].upper() in LETTERS and question.options:
        index = LETTERS.index(answer[:1].upper())
        if index < len(question.options):
            return f"{answer[:1].upper()}. {question.options[index]}"
    return answer


def section_marks_text(section):
    if section["each"]:
        return f"{section['count']} × {section['each']} = {section['total']} marks"
    return f"{section['total']} marks"


def header_lines(paper):
    lines = []
    if paper.institute:
        lines.append(("institute", paper.institute))
    course = paper.course.name + (f" ({paper.course.code})" if paper.course.code else "")
    lines.append(("course", course))
    lines.append(("title", paper.title))
    return lines


# ------------------------------------------------------------------ Word (.docx)
def _docx_border(paragraph, side="bottom"):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    edge = OxmlElement(f"w:{side}")
    for name, value in (("val", "single"), ("sz", "8"), ("space", "1"), ("color", "000000")):
        edge.set(qn(f"w:{name}"), value)
    borders.append(edge)
    p_pr.append(borders)


def _docx_page_number(paragraph):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    paragraph.alignment = 1
    paragraph.add_run("Page ")
    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            element = OxmlElement("w:fldChar")
            element.set(qn("w:fldCharType"), kind)
        else:
            element = OxmlElement("w:instrText")
            element.set(qn("xml:space"), "preserve")
            element.text = text
        run._r.append(element)


def build_docx(paper, key=False):
    from docx import Document
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt

    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2)
    section.top_margin = section.bottom_margin = Cm(2)
    text_width = Cm(17)

    normal = document.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(11)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.paragraph_format.space_after = Pt(4)

    def centered(text, size, bold=False, after=2):
        p = document.add_paragraph()
        p.alignment = 1
        p.paragraph_format.space_after = Pt(after)
        run = p.add_run(text)
        run.bold, run.font.size = bold, Pt(size)
        return p

    total = paper.total_marks
    sizes = {"institute": (15, True), "course": (12, True), "title": (11, False)}
    for kind, text in header_lines(paper):
        size, bold = sizes[kind]
        centered(("Answer Key: " if key and kind == "title" else "") + text, size, bold)

    info = document.add_paragraph()
    info.paragraph_format.tab_stops.add_tab_stop(text_width, WD_TAB_ALIGNMENT.RIGHT)
    info.paragraph_format.space_before = Pt(6)
    run = info.add_run(f"Time: {paper.duration_minutes} minutes\tTotal marks: {total}")
    run.bold = True
    _docx_border(info, "top")
    _docx_border(info, "bottom")

    if not key:
        document.add_paragraph("Name: ______________________________    Roll No: ______________")
        if paper.instructions:
            p = document.add_paragraph()
            p.add_run("Instructions: ").bold = True
            p.add_run(paper.instructions)

    for s in paper.sections():
        head = document.add_paragraph()
        head.paragraph_format.tab_stops.add_tab_stop(text_width, WD_TAB_ALIGNMENT.RIGHT)
        head.paragraph_format.space_before = Pt(12)
        head.paragraph_format.keep_with_next = True
        head.add_run(f"Section {s['letter']}: {s['title']}").bold = True
        head.add_run("\t" + section_marks_text(s))
        _docx_border(head, "bottom")

        for number, item in s["items"]:
            q = item.question
            p = document.add_paragraph()
            p.paragraph_format.left_indent = Cm(1)
            p.paragraph_format.first_line_indent = Cm(-1)
            p.paragraph_format.keep_with_next = bool(q.options) and not key
            p.paragraph_format.space_before = Pt(4)
            p.add_run(f"Q{number}.\t").bold = True
            if key:
                p.add_run(q.text)
                p.add_run(f"  [{item.marks}]").bold = True
                a = document.add_paragraph()
                a.paragraph_format.left_indent = Cm(1)
                a.add_run("Answer: ").bold = True
                a.add_run(mcq_answer_text(q))
                if q.explanation:
                    e = document.add_paragraph()
                    e.paragraph_format.left_indent = Cm(1)
                    e.add_run(q.explanation).italic = True
            else:
                p.add_run(q.text)
                p.add_run(f"  [{item.marks}]").bold = True
                for index, option in enumerate(q.options or []):
                    o = document.add_paragraph(f"{LETTERS[index]}.  {option}")
                    o.paragraph_format.left_indent = Cm(1.6)
                    o.paragraph_format.space_after = Pt(0)

    if not key:
        end = document.add_paragraph("*** End of paper ***")
        end.alignment = 1
        end.paragraph_format.space_before = Pt(14)
    _docx_page_number(section.footer.paragraphs[0])

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# ------------------------------------------------------------------ PDF
_FONTS = {}


def _find_fonts():
    """A Unicode TrueType font (Arial on Windows, DejaVu or Liberation on Linux), else None."""
    windows = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    candidates = [
        (os.path.join(windows, "arial.ttf"), os.path.join(windows, "arialbd.ttf"), os.path.join(windows, "ariali.ttf")),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf"),
        ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf", "/Library/Fonts/Arial Italic.ttf"),
    ]
    for regular, bold, italic in candidates:
        if all(os.path.exists(p) for p in (regular, bold, italic)):
            return regular, bold, italic
    return None


def _fonts():
    if not _FONTS:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        found = _find_fonts()
        if found:
            for name, path in zip(("PF-Regular", "PF-Bold", "PF-Italic"), found):
                pdfmetrics.registerFont(TTFont(name, path))
            # lets <b> and <i> inside a paragraph switch to the bold and italic files
            pdfmetrics.registerFontFamily(
                "PF-Regular", normal="PF-Regular", bold="PF-Bold", italic="PF-Italic", boldItalic="PF-Bold"
            )
            _FONTS.update(regular="PF-Regular", bold="PF-Bold", italic="PF-Italic", unicode=True)
        else:
            _FONTS.update(regular="Helvetica", bold="Helvetica-Bold", italic="Helvetica-Oblique", unicode=False)
    return _FONTS


def _pdf_text(text, unicode_ok):
    text = text or ""
    if not unicode_ok:
        for old, new in FALLBACK_REPLACEMENTS.items():
            text = text.replace(old, new)
        text = text.encode("cp1252", "replace").decode("cp1252")
    return escape(text).replace("\n", "<br/>")


def build_pdf(paper, key=False):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    f = _fonts()

    def t(text):
        return _pdf_text(text, f["unicode"])

    base = ParagraphStyle("base", fontName=f["regular"], fontSize=10.5, leading=14.5, spaceAfter=3)
    centre = ParagraphStyle("centre", parent=base, alignment=TA_CENTER, spaceAfter=2)
    right = ParagraphStyle("right", parent=base, alignment=TA_RIGHT)
    bold = ParagraphStyle("bold", parent=base, fontName=f["bold"])
    question = ParagraphStyle("question", parent=base, leftIndent=26, firstLineIndent=-26, spaceBefore=5)
    option = ParagraphStyle("option", parent=base, leftIndent=40, spaceAfter=0)
    answer = ParagraphStyle("answer", parent=base, leftIndent=26)
    note = ParagraphStyle("note", parent=answer, fontName=f["italic"], textColor=colors.HexColor("#444444"))

    story = []
    sizes = {"institute": (15, True), "course": (12, True), "title": (11, False)}
    for kind, text in header_lines(paper):
        size, is_bold = sizes[kind]
        label = ("Answer Key: " if key and kind == "title" else "") + text
        story.append(Paragraph(t(label), ParagraphStyle(kind, parent=centre, fontName=f["bold"] if is_bold else f["regular"],
                                                        fontSize=size, leading=size + 4)))
    story.append(Spacer(1, 6))

    info = Table(
        [[Paragraph(f"<b>Time: {paper.duration_minutes} minutes</b>", base),
          Paragraph(f"<b>Total marks: {paper.total_marks}</b>", right)]],
        colWidths=[8.5 * cm, 8.5 * cm],
    )
    info.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 1, colors.black), ("LINEBELOW", (0, 0), (-1, 0), 1, colors.black),
                              ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story += [info, Spacer(1, 6)]
    if not key:
        story.append(Paragraph("Name: ______________________________ &nbsp;&nbsp;&nbsp; Roll No: ______________", base))
        if paper.instructions:
            story.append(Paragraph(f"<b>Instructions:</b> {t(paper.instructions)}", base))

    for s in paper.sections():
        head = Table(
            [[Paragraph(f"<b>Section {s['letter']}: {t(s['title'])}</b>", base), Paragraph(t(section_marks_text(s)), right)]],
            colWidths=[11 * cm, 6 * cm],
        )
        head.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        story += [Spacer(1, 8), head]
        for number, item in s["items"]:
            q = item.question
            block = [Paragraph(f"<b>Q{number}.</b>&nbsp;&nbsp;{t(q.text)} <b>[{item.marks}]</b>", question)]
            if key:
                block.append(Paragraph(f"<b>Answer:</b> {t(mcq_answer_text(q))}", answer))
                if q.explanation:
                    block.append(Paragraph(t(q.explanation), note))
            else:
                for index, text in enumerate(q.options or []):
                    block.append(Paragraph(f"{LETTERS[index]}.&nbsp;&nbsp;{t(text)}", option))
            story.append(KeepTogether(block))
    if not key:
        story += [Spacer(1, 14), Paragraph("*** End of paper ***", centre)]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(f["regular"], 9)
        canvas.drawCentredString(A4[0] / 2, 1.1 * cm, f"Page {doc.page}")
        canvas.restoreState()

    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm, bottomMargin=2 * cm,
                      title=paper.title, author="PaperForge").build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
