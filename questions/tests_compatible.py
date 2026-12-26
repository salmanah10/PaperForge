import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from django.test import TestCase

from . import llm


class FakeService:
    """A tiny local web server that pretends to be Groq or Ollama."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append({"path": self.path, "auth": self.headers.get("Authorization"), "ua": self.headers.get("User-Agent"), "body": body})
                status, payload = outer.replies.pop(0)
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def ok(text):
    return 200, {"choices": [{"message": {"content": text}}]}


class CompatibleProviderTests(TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in list(os.environ):
            if name.startswith(("GROQ", "OLLAMA", "OPENAI", "GEMINI", "ANTHROPIC", "LLM_", "GOOGLE")):
                os.environ.pop(name)
        for patch in (mock.patch("questions.llm._load_env"), mock.patch("time.sleep")):
            patch.start()
            self.addCleanup(patch.stop)

    def service(self, replies):
        service = FakeService(replies)
        self.addCleanup(service.close)
        return service

    def test_provider_choice_and_sizes(self):
        os.environ["GROQ_API_KEY"] = "k"
        self.assertEqual(llm.provider(), "groq")
        self.assertEqual(llm.max_context_chars(), 6000)
        os.environ["LLM_PROVIDER"] = "ollama"
        self.assertEqual(llm.model_name(), "llama3.2:3b")
        os.environ["LLM_MAX_CONTEXT_CHARS"] = "3000"
        self.assertEqual(llm.max_context_chars(), 3000)

    def test_groq_request_and_answer(self):
        service = self.service([ok('{"questions": []}')])
        os.environ.update(LLM_PROVIDER="groq", GROQ_API_KEY="secret", GROQ_BASE_URL=service.url, GROQ_MODEL="m1")
        self.assertEqual(llm.complete("hello", system="be brief"), '{"questions": []}')
        sent = service.requests[0]
        self.assertEqual(sent["path"], "/v1/chat/completions")
        self.assertEqual(sent["auth"], "Bearer secret")
        self.assertTrue(sent["ua"].startswith("PaperForge"))  # not Python-urllib (blocked by some firewalls)
        self.assertEqual(sent["body"]["model"], "m1")
        self.assertEqual([m["role"] for m in sent["body"]["messages"]], ["system", "user"])

    def test_ollama_needs_no_key(self):
        service = self.service([ok("hi")])
        os.environ.update(LLM_PROVIDER="ollama", OLLAMA_BASE_URL=service.url, OLLAMA_MODEL="tiny")
        self.assertEqual(llm.complete("x"), "hi")

    def test_rate_limit_is_retried(self):
        service = self.service([(429, {"error": "slow down"}), ok("done")])
        os.environ.update(LLM_PROVIDER="groq", GROQ_API_KEY="k", GROQ_BASE_URL=service.url, GROQ_MODEL="m")
        self.assertEqual(llm.complete("x"), "done")
        self.assertEqual(len(service.requests), 2)

    def test_json_mode_not_supported_falls_back(self):
        service = self.service([(400, {"error": "response_format is not supported"}), ok("plain")])
        os.environ.update(LLM_PROVIDER="groq", GROQ_API_KEY="k", GROQ_BASE_URL=service.url, GROQ_MODEL="m")
        self.assertEqual(llm.complete("x"), "plain")
        self.assertIn("response_format", service.requests[0]["body"])
        self.assertNotIn("response_format", service.requests[1]["body"])

    def test_friendly_errors(self):
        cases = [
            (401, "key was rejected"),
            (403, "refused the request"),
            (404, "was not found"),
            (413, "too large"),
        ]
        for status, expected in cases:
            service = self.service([(status, {"error": "x"})])
            os.environ.update(LLM_PROVIDER="groq", GROQ_API_KEY="k", GROQ_BASE_URL=service.url, GROQ_MODEL="m")
            with self.assertRaises(llm.LLMError) as ctx:
                llm.complete("x")
            self.assertIn(expected, str(ctx.exception).lower())

    def test_missing_key_and_ollama_not_running(self):
        os.environ["LLM_PROVIDER"] = "groq"
        with self.assertRaises(llm.LLMError) as ctx:
            llm.complete("x")
        self.assertIn("GROQ_API_KEY", str(ctx.exception))
        os.environ.update(LLM_PROVIDER="ollama", OLLAMA_BASE_URL="http://127.0.0.1:9/v1")
        with self.assertRaises(llm.LLMError) as ctx:
            llm.complete("x")
        self.assertIn("Ollama is not running", str(ctx.exception))


class ChainAndOpenRouterTests(CompatibleProviderTests):
    def test_openrouter_request(self):
        service = self.service([ok("hi")])
        os.environ.update(
            LLM_PROVIDER="openrouter", OPENROUTER_API_KEY="k", OPENROUTER_BASE_URL=service.url,
            OPENROUTER_FALLBACK_MODELS="a:free, b:free",
        )
        self.assertEqual(llm.complete("x"), "hi")
        body = service.requests[0]["body"]
        self.assertEqual(body["model"], "openrouter/free")
        self.assertEqual(body["models"], ["openrouter/free", "a:free", "b:free"])

    def test_chain_falls_through_to_next_provider(self):
        groq = self.service([(503, {"error": "busy"})] * 5)
        router = self.service([ok("from openrouter")])
        os.environ.update(
            LLM_PROVIDER="groq,openrouter", GROQ_API_KEY="k", GROQ_BASE_URL=groq.url, GROQ_MODEL="m",
            OPENROUTER_API_KEY="k", OPENROUTER_BASE_URL=router.url,
        )
        self.assertEqual(llm.provider(), "groq")
        self.assertEqual(llm.complete("x"), "from openrouter")
        self.assertGreaterEqual(len(groq.requests), 1)

    def test_chain_skips_provider_without_key(self):
        router = self.service([ok("ok")])
        os.environ.update(LLM_PROVIDER="groq,openrouter", OPENROUTER_API_KEY="k", OPENROUTER_BASE_URL=router.url)
        self.assertEqual(llm.complete("x"), "ok")

    def test_all_fail_message_names_each_provider(self):
        os.environ.update(LLM_PROVIDER="groq,openrouter")
        with self.assertRaises(llm.LLMError) as ctx:
            llm.complete("x")
        message = str(ctx.exception)
        self.assertIn("groq", message)
        self.assertIn("openrouter", message)

    def test_auto_chain_from_keys(self):
        os.environ.update(GROQ_API_KEY="a", OPENROUTER_API_KEY="b", GEMINI_API_KEY="c")
        self.assertEqual(llm.providers(), ["groq", "openrouter", "gemini"])

    def test_daily_limit_message(self):
        service = self.service([(429, {"error": {"message": "Rate limit exceeded: free-models-per-day"}})] * 5)
        os.environ.update(LLM_PROVIDER="openrouter", OPENROUTER_API_KEY="k", OPENROUTER_BASE_URL=service.url)
        with self.assertRaises(llm.LLMError) as ctx:
            llm.complete("x")
        self.assertIn("daily limit", str(ctx.exception).lower())
