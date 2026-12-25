"""Split a material's extracted text into small chunks.

Rules:
- one chunk per slide or page when it has enough text;
- very short slides (titles, one-liners) are merged with the next ones;
- long pages or documents are split by paragraphs into parts of at most
  MAX_WORDS words.
"""
import re

from django.db import transaction

from .models import Chunk

MAX_WORDS = 220
MIN_WORDS = 40

SECTION_RE = re.compile(r"^\[((?:Page|Slide) \d+|Document)\]\s*$", re.MULTILINE)
LABEL_RE = re.compile(r"^(Page|Slide) (\d+)$")


def split_sections(text):
    """Return [(label, body)] using the [Slide N] / [Page N] markers."""
    matches = list(SECTION_RE.finditer(text))
    if not matches:
        body = text.strip()
        return [("Text", body)] if body else []
    sections = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end].strip()
        if body:
            sections.append((m.group(1), body))
    return sections


def split_long(body, max_words=MAX_WORDS):
    """Split a long text by lines into parts of at most max_words words."""
    parts, current, count = [], [], 0
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        words = line.split()
        if len(words) > max_words:  # one huge line: cut it by words
            if current:
                parts.append("\n".join(current))
                current, count = [], 0
            for i in range(0, len(words), max_words):
                parts.append(" ".join(words[i:i + max_words]))
            continue
        if current and count + len(words) > max_words:
            parts.append("\n".join(current))
            current, count = [], 0
        current.append(line)
        count += len(words)
    if current:
        parts.append("\n".join(current))
    return parts


def label_range(labels):
    if len(labels) == 1:
        return labels[0]
    first, last = LABEL_RE.match(labels[0]), LABEL_RE.match(labels[-1])
    if first and last and first.group(1) == last.group(1):
        return f"{first.group(1)}s {first.group(2)}-{last.group(2)}"
    return f"{labels[0]} to {labels[-1]}"


def build_chunks(text, max_words=MAX_WORDS, min_words=MIN_WORDS):
    """Return a list of (label, text) chunks."""
    chunks, labels, texts, words_in_buffer = [], [], [], 0

    def flush():
        nonlocal labels, texts, words_in_buffer
        if texts:
            chunks.append((label_range(labels), "\n\n".join(texts)))
        labels, texts, words_in_buffer = [], [], 0

    for label, body in split_sections(text):
        words = len(body.split())
        if words > max_words:
            flush()
            for i, part in enumerate(split_long(body, max_words), start=1):
                chunks.append((f"{label} (part {i})", part))
            continue
        if words_in_buffer + words > max_words:
            flush()
        labels.append(label)
        texts.append(body)
        words_in_buffer += words
        if words_in_buffer >= min_words:
            flush()
    flush()
    return chunks


@transaction.atomic
def rebuild_chunks(material):
    """Delete the old chunks of a material and create new ones."""
    material.chunks.all().delete()
    if not material.extracted_text.strip():
        return 0
    pieces = build_chunks(material.extracted_text)
    Chunk.objects.bulk_create(
        [Chunk(material=material, position=i, label=label, text=text)
         for i, (label, text) in enumerate(pieces)]
    )
    return len(pieces)
