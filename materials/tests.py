from django.contrib.auth import get_user_model
from django.test import TestCase

from courses.models import Course, Topic

from .chunking import build_chunks, label_range, rebuild_chunks, split_long
from .models import Chunk, Material
from .search import bm25, retrieve, search_chunks, tokens

User = get_user_model()


def make_material(course, title, text, topic=None):
    return Material.objects.create(
        course=course, topic=topic, title=title, file="materials/x.pdf",
        file_type="pdf", extracted_text=text, status=Material.DONE,
    )


class ChunkingTests(TestCase):
    def test_label_range(self):
        self.assertEqual(label_range(["Slide 3"]), "Slide 3")
        self.assertEqual(label_range(["Slide 3", "Slide 4", "Slide 5"]), "Slides 3-5")
        self.assertEqual(label_range(["Page 1", "Page 2"]), "Pages 1-2")

    def test_short_slides_are_merged(self):
        text = "[Slide 1]\nSorting\n\n[Slide 2]\nBubble sort\n\n[Slide 3]\n" + "word " * 60
        chunks = build_chunks(text)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0][0], "Slides 1-3")

    def test_long_slide_is_kept_alone(self):
        text = "[Slide 1]\n" + "alpha " * 50 + "\n\n[Slide 2]\n" + "beta " * 50
        labels = [label for label, _ in build_chunks(text)]
        self.assertEqual(labels, ["Slide 1", "Slide 2"])

    def test_long_page_is_split(self):
        body = "\n".join("line number %d has some words in it" % i for i in range(200))
        parts = split_long(body, 100)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p.split()) <= 100 for p in parts))
        chunks = build_chunks("[Page 1]\n" + body, max_words=100)
        self.assertTrue(chunks[0][0].startswith("Page 1 (part 1)"))

    def test_text_without_markers(self):
        self.assertEqual(build_chunks("just some plain text")[0][0], "Text")
        self.assertEqual(build_chunks("   "), [])

    def test_rebuild_replaces_old_chunks(self):
        teacher = User.objects.create_user("t@x.com", "t@x.com", "pw12345678")
        course = Course.objects.create(teacher=teacher, name="DS")
        m = make_material(course, "L1", "[Slide 1]\n" + "word " * 60)
        self.assertEqual(rebuild_chunks(m), 1)
        self.assertEqual(rebuild_chunks(m), 1)
        self.assertEqual(Chunk.objects.filter(material=m).count(), 1)


class SearchTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user("t@x.com", "t@x.com", "pw12345678")
        self.course = Course.objects.create(teacher=self.teacher, name="DS")
        self.arrays = Topic.objects.create(course=self.course, title="Arrays", weightage=50)
        self.sorting = Topic.objects.create(course=self.course, title="Sorting", weightage=50)
        a = make_material(self.course, "Arrays slides",
                          "[Slide 1]\n" + "An array stores items in contiguous memory. " * 6, self.arrays)
        s = make_material(self.course, "Sorting slides",
                          "[Slide 1]\n" + "Merge sort divides the list and merges sorted halves. " * 6, self.sorting)
        rebuild_chunks(a)
        rebuild_chunks(s)

    def test_tokens_ignore_stop_words_and_stem(self):
        self.assertEqual(tokens("The sorting of arrays"), ["sort", "array"])

    def test_best_match_first(self):
        results = search_chunks(self.course, "merge sort")
        self.assertEqual(results[0][0].material.title, "Sorting slides")

    def test_no_match_and_empty_query(self):
        self.assertEqual(search_chunks(self.course, "quantum physics"), [])
        self.assertEqual(search_chunks(self.course, "the of and"), [])

    def test_topic_filter(self):
        results = search_chunks(self.course, "memory sort", topic=self.arrays)
        self.assertTrue(all(c.material.topic_id == self.arrays.id for c, _ in results))

    def test_retrieve_puts_attached_files_first(self):
        chunks = retrieve(self.sorting)
        self.assertEqual(chunks[0].material.title, "Sorting slides")

    def test_search_page_is_private(self):
        other = User.objects.create_user("o@x.com", "o@x.com", "pw12345678")
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(f"/materials/search/{self.course.pk}/?q=array").status_code, 200)
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/materials/search/{self.course.pk}/?q=array").status_code, 404)
