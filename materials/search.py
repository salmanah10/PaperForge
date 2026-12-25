"""Keyword search over chunks (BM25 ranking, no external service needed)."""
import math
import re
from collections import Counter

from .models import Chunk

STOP_WORDS = set(
    "a an and are as at be by for from has have how in is it its of on or that the "
    "this to was were what when where which who why with you your can do does did not "
    "about into than then there these those their they we i".split()
)


def stem(word):
    """Very light stemming: sorting/sorted -> sort, arrays -> array."""
    for suffix in ("ing", "ed"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def tokens(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [stem(w) for w in words if w not in STOP_WORDS and len(w) > 1]


def bm25(chunks, query, k1=1.5, b=0.75):
    """Return [(chunk, score)] for chunks that match the query, best first."""
    query_terms = set(tokens(query))
    if not query_terms or not chunks:
        return []
    docs = [Counter(tokens(c.text)) for c in chunks]
    lengths = [sum(d.values()) for d in docs]
    avg_len = (sum(lengths) / len(lengths)) or 1
    n = len(chunks)
    results = []
    for chunk, doc, length in zip(chunks, docs, lengths):
        score = 0.0
        for term in query_terms:
            tf = doc.get(term, 0)
            if not tf:
                continue
            df = sum(1 for d in docs if term in d)
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            score += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * length / avg_len))
        if score > 0:
            results.append((chunk, score))
    results.sort(key=lambda item: -item[1])
    return results


def course_chunks(course):
    return list(
        Chunk.objects.filter(material__course=course).select_related("material", "material__topic")
    )


def search_chunks(course, query, topic=None, limit=10):
    chunks = course_chunks(course)
    if topic is not None:
        chunks = [c for c in chunks if c.material.topic_id == topic.id]
    return bm25(chunks, query)[:limit]


def retrieve(topic, limit=6):
    """Chunks to give the AI for one topic.

    Chunks of files attached to the topic come first (best match first),
    then the best matching chunks from the rest of the course.
    """
    chunks = course_chunks(topic.course)
    scores = {c.id: s for c, s in bm25(chunks, topic.title)}
    attached = [c for c in chunks if c.material.topic_id == topic.id]
    attached.sort(key=lambda c: (-scores.get(c.id, 0), c.material_id, c.position))
    others = [c for c in chunks if c.material.topic_id != topic.id and c.id in scores]
    others.sort(key=lambda c: -scores[c.id])
    return (attached + others)[:limit]
