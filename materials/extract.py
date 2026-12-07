"""Read text from PDF, PowerPoint and Word files.

Each function returns a list of (label, text) pieces, for example
("Slide 3", "..."). Keeping the label lets the next step (chunking) know
where each piece of text came from.
"""


def extract_pdf(path):
    import pymupdf  # PyMuPDF

    pieces = []
    with pymupdf.open(path) as doc:
        for number, page in enumerate(doc, start=1):
            pieces.append((f"Page {number}", page.get_text().strip()))
    return pieces


def extract_pptx(path):
    from pptx import Presentation

    pieces = []
    prs = Presentation(path)
    for number, slide in enumerate(prs.slides, start=1):
        lines = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    text = "".join(run.text for run in paragraph.runs).strip()
                    if text:
                        lines.append(text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if cells:
                        lines.append(" | ".join(cells))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append("Notes: " + notes)
        pieces.append((f"Slide {number}", "\n".join(lines)))
    return pieces


def extract_docx(path):
    import docx

    document = docx.Document(path)
    lines = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                lines.append(" | ".join(cells))
    return [("Document", "\n".join(lines))]


EXTRACTORS = {"pdf": extract_pdf, "pptx": extract_pptx, "docx": extract_docx}


def extract_text(path, file_type):
    """Return the whole text of a file as one string with [Page/Slide] markers."""
    pieces = EXTRACTORS[file_type](path)
    parts = [f"[{label}]\n{text}" for label, text in pieces if text]
    return "\n\n".join(parts)
