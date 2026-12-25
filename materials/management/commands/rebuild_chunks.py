from django.core.management.base import BaseCommand

from materials.chunking import rebuild_chunks
from materials.models import Material


class Command(BaseCommand):
    help = "Create chunks for every material whose text was extracted."

    def handle(self, *args, **options):
        total = 0
        for material in Material.objects.filter(status=Material.DONE):
            count = rebuild_chunks(material)
            total += count
            self.stdout.write(f"{material.title}: {count} chunks")
        self.stdout.write(self.style.SUCCESS(f"Done. {total} chunks created."))
