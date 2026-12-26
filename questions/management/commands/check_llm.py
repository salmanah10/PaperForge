from django.core.management.base import BaseCommand

from questions import llm


class Command(BaseCommand):
    help = "Send one small test request to the AI service."

    def handle(self, *args, **options):
        llm._load_env()
        for name in llm.providers():
            self.stdout.write(f"Provider: {name}   Model: {llm.model_for(name)}")
        try:
            answer = llm.complete('Reply with this JSON only: {"ok": true}')
        except llm.LLMError as exc:
            self.stdout.write(self.style.ERROR(str(exc)))
            return
        self.stdout.write(self.style.SUCCESS("The AI service answered: " + answer.strip()[:200]))
