import io

import docx
import pymupdf
from django.contrib.auth import get_user_model
from django.test import TestCase

from courses.models import Course, Topic
from questions.models import Question

from . import export
from .models import Paper, PaperQuestion

User = get_user_model()


def pdf_text(data):
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        return "\n".join(page.get_text() for page in pdf)


def docx_text(data):
    document = docx.Document(io.BytesIO(data))
    return "\n".join(p.text for p in document.paragraphs)


class ExportTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user("t@x.com", "t@x.com", "pw12345678")
        self.other = User.objects.create_user("o@x.com", "o@x.com", "pw12345678")
        self.course = Course.objects.create(teacher=self.teacher, name="Data Structures", code="CS201")
        self.topic = Topic.objects.create(course=self.course, title="Sorting", weightage=100)
        self.paper = Paper.objects.create(
            course=self.course, title="Mid-Term", institute="UET Lahore", duration_minutes=90,
            instructions="Attempt all questions & show working.",
        )
        specs = [
            ("mcq", "Which sort runs in O(n log n) <time> & is stable?", ["Bubble", "Merge → sort", "Selection", "Heap"], "B", "Merge sort halves the list.", 1),
            ("mcq", "Second MCQ?", ["one", "two", "three", "four"], "C", "", 1),
            ("short", "Define a stack.", [], "A LIFO structure.", "", 2),
            ("theory", "Explain merge sort in detail. " * 12, [], "Divide, sort halves, merge.", "", 5),
            ("numerical", "Sort 5, 2, 9 and give the number of comparisons.", [], "3", "Step 1: compare 5 and 2.", 5),
        ]
        for position, (qtype, text, options, answer, explanation, marks) in enumerate(specs):
            q = Question.objects.create(course=self.course, topic=self.topic, qtype=qtype, difficulty="easy",
                                        text=text, options=options, answer=answer, explanation=explanation, marks=marks)
            PaperQuestion.objects.create(paper=self.paper, question=q, position=position, marks=marks)
        self.client.force_login(self.teacher)

    def url(self, fmt, kind=None):
        return f"/papers/{self.paper.pk}/export/{fmt}/" + (f"?kind={kind}" if kind else "")

    def test_pdf_paper(self):
        r = self.client.get(self.url("pdf"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertIn('filename="data-structures-mid-term.pdf"', r["Content-Disposition"])
        text = pdf_text(r.content)
        for expected in ("UET Lahore", "Data Structures (CS201)", "Time: 90 minutes", "Total marks: 14",
                         "Section A: Multiple Choice Questions", "2 × 1 = 2 marks", "Q1.", "Q5.", "Merge",
                         "Attempt all questions & show working.", "<time>", "End of paper"):
            self.assertIn(expected, text)
        self.assertNotIn("Answer:", text)

    def test_pdf_answer_key(self):
        r = self.client.get(self.url("pdf", "key"))
        self.assertIn("data-structures-mid-term-answer-key.pdf", r["Content-Disposition"])
        text = pdf_text(r.content)
        self.assertIn("Answer Key: Mid-Term", text)
        self.assertIn("Answer: B. Merge", text)
        self.assertIn("Answer: C. three", text)
        self.assertIn("Merge sort halves the list.", text)
        self.assertNotIn("Name: ____", text)

    def test_docx_paper(self):
        r = self.client.get(self.url("docx"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("wordprocessingml", r["Content-Type"])
        self.assertTrue(r.content.startswith(b"PK"))
        text = docx_text(r.content)
        for expected in ("UET Lahore", "Data Structures (CS201)", "Time: 90 minutes\tTotal marks: 14",
                         "Section A: Multiple Choice Questions\t2 × 1 = 2 marks", "Q1.\tWhich sort runs", "[1]", "A.  Bubble",
                         "B.  Merge → sort", "Instructions: Attempt all questions & show working.", "End of paper"):
            self.assertIn(expected, text)
        self.assertNotIn("Answer:", text)

    def test_docx_answer_key(self):
        text = docx_text(self.client.get(self.url("docx", "key")).content)
        self.assertIn("Answer Key: Mid-Term", text)
        self.assertIn("Answer: B. Merge → sort", text)
        self.assertIn("Answer: 3", text)
        self.assertNotIn("A.  Bubble", text)

    def test_pdf_is_multi_page_for_long_papers(self):
        for i in range(40):
            q = Question.objects.create(course=self.course, qtype="short", difficulty="easy", text=f"Filler question {i}?", answer="x")
            PaperQuestion.objects.create(paper=self.paper, question=q, position=100 + i, marks=2)
        with pymupdf.open(stream=self.client.get(self.url("pdf")).content, filetype="pdf") as pdf:
            self.assertGreater(len(pdf), 1)
            self.assertIn("Page 2", pdf[1].get_text())

    def test_unknown_format_and_empty_paper(self):
        self.assertEqual(self.client.get(f"/papers/{self.paper.pk}/export/exe/").status_code, 404)
        empty = Paper.objects.create(course=self.course, title="Empty")
        r = self.client.get(f"/papers/{empty.pk}/export/pdf/")
        self.assertEqual(r.status_code, 302)

    def test_privacy(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url("pdf")).status_code, 404)
        self.assertEqual(self.client.get(self.url("docx", "key")).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.url("pdf")).status_code, 302)

    def test_detail_page_has_download_links(self):
        page = self.client.get(f"/papers/{self.paper.pk}/").content.decode()
        self.assertIn(f"/papers/{self.paper.pk}/export/pdf/", page)
        self.assertIn(f"/papers/{self.paper.pk}/export/docx/?kind=key", page)

    def test_fallback_font_replaces_unsupported_symbols(self):
        self.assertEqual(export._pdf_text("a → b ≤ c", unicode_ok=False), "a -&gt; b &lt;= c")
        self.assertEqual(export._pdf_text("a → b", unicode_ok=True), "a → b")
        self.assertEqual(export._pdf_text("x & y\nz", unicode_ok=True), "x &amp; y<br/>z")
