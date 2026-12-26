import json
import os
import urllib.request

from django.core.management.base import BaseCommand

from questions import llm


class Command(BaseCommand):
    help = "List the models your AI provider offers (set in .env)."

    def add_arguments(self, parser):
        parser.add_argument("provider", nargs="?", help="groq, openrouter, gemini or ollama")

    def handle(self, *args, **options):
        llm._load_env()
        name = (options.get("provider") or llm.provider()).lower()
        self.stdout.write(f"Provider: {name}   Model in use now: {llm.model_for(name)}\n")
        try:
            if name == "gemini":
                names = self._gemini()
            elif name == "claude":
                self.stdout.write("Claude models: claude-haiku-5-5, claude-sonnet-5-5 (see the Anthropic console).")
                return
            else:
                names = self._compatible(name)
        except Exception as exc:
            self.stdout.write(self.style.ERROR("Could not read the model list: " + str(exc)[:200]))
            return
        self.stdout.write("Models you can put in the model line of .env:")
        for item in sorted(names):
            self.stdout.write("  " + item)

    def _gemini(self):
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("No GEMINI_API_KEY in .env")
        from google import genai

        client = genai.Client(api_key=api_key)
        return [
            m.name.replace("models/", "")
            for m in client.models.list()
            if "generateContent" in (getattr(m, "supported_actions", None) or [])
        ]

    def _compatible(self, name):
        base, key, _ = llm.compatible_settings(name)
        request = urllib.request.Request(base + "/models", headers={"Authorization": "Bearer " + key, "User-Agent": llm.USER_AGENT})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
        ids = [m["id"] for m in data.get("data", [])]
        if name == "openrouter":  # only the free ones
            ids = [i for i in ids if i.endswith(":free") or i == "openrouter/free"]
        return ids
