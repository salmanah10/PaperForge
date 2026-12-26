"""The only file that talks to an AI provider.

Choose the provider in the `.env` file (project folder). Free options:

  Groq (free, no card, very fast):
      LLM_PROVIDER=groq
      GROQ_API_KEY=your-key
      GROQ_MODEL=llama-3.3-70b-versatile       (run: python manage.py list_models)

  Ollama (free, runs on your own computer, no internet or limits):
      LLM_PROVIDER=ollama
      OLLAMA_MODEL=llama3.2:3b

  Gemini (free tier, can be busy):
      LLM_PROVIDER=gemini
      GEMINI_API_KEY=your-key
      GEMINI_MODEL=gemini-3.8-flash

  Claude (paid):
      LLM_PROVIDER=claude
      ANTHROPIC_API_KEY=your-key
      CLAUDE_MODEL=claude-haiku-5-5

  OpenRouter (free models, 50 requests a day):
      LLM_PROVIDER=openrouter
      OPENROUTER_API_KEY=your-key
      OPENROUTER_MODEL=openrouter/free
      OPENROUTER_FALLBACK_MODELS=model-one:free,model-two:free   (optional)

  Any other OpenAI-compatible service:
      LLM_PROVIDER=openai
      OPENAI_BASE_URL=https://example.com/v1
      OPENAI_API_KEY=your-key
      OPENAI_MODEL=model-name

You can chain providers. If the first one is busy or out of free requests,
the next one is tried automatically:
      LLM_PROVIDER=groq,openrouter,gemini

Optional: LLM_MAX_CONTEXT_CHARS and LLM_MAX_OUTPUT_TOKENS lower the size of each
request, which helps with small free limits.
"""
import json
import os
import time
import urllib.error
import urllib.request

from django.conf import settings

DEFAULT_CLAUDE_MODEL = "claude-haiku-5-5"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
USER_AGENT = "PaperForge/1.0 (Django exam paper generator)"
RETRY_DELAYS = (2, 5, 10)  # seconds to wait when the service is busy
MAX_OUTPUT_TOKENS = 6000


last_call = {}  # provider, model and seconds of the most recent successful request


class LLMError(Exception):
    """A problem the teacher can understand (missing key, limit reached...)."""


def _load_env():
    try:
        from dotenv import load_dotenv

        load_dotenv(settings.BASE_DIR / ".env", override=True)
    except ImportError:
        pass


COMPATIBLE = {
    # name: (default base URL, key variable, model variable, default model)
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "GROQ_MODEL", "llama-3.3-70b-versatile"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "openrouter/free"),
    "ollama": ("http://localhost:11434/v1", None, "OLLAMA_MODEL", "llama3.2:3b"),
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY", "OPENAI_MODEL", ""),
}
# smaller requests for free or small models
DEFAULT_CONTEXT = {"groq": 6000, "openrouter": 8000, "ollama": 5000}
DEFAULT_OUTPUT = {"groq": 3000, "openrouter": 3000, "ollama": 3000}


KNOWN = ("claude", "gemini", "groq", "openrouter", "ollama", "openai")


def providers():
    """The providers to try, in order (from LLM_PROVIDER, or from the keys found)."""
    raw = os.environ.get("LLM_PROVIDER", "")
    names = []
    for part in raw.split(","):
        part = part.strip().lower()
        part = "claude" if part == "anthropic" else part
        if part in KNOWN and part not in names:
            names.append(part)
    if names:
        return names
    for name, variable in (
        ("groq", "GROQ_API_KEY"),
        ("openrouter", "OPENROUTER_API_KEY"),
        ("gemini", "GEMINI_API_KEY"),
        ("claude", "ANTHROPIC_API_KEY"),
    ):
        if os.environ.get(variable):
            names.append(name)
    return names or ["gemini"]


def provider():
    return providers()[0]


def model_for(name):
    if name == "claude":
        return os.environ.get("CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL)
    if name == "gemini":
        return os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    _, _, model_var, default = COMPATIBLE[name]
    return os.environ.get(model_var, default)


def model_name():
    return model_for(provider())


def max_context_chars():
    _load_env()
    default = min(DEFAULT_CONTEXT.get(p, 12000) for p in providers())
    return int(os.environ.get("LLM_MAX_CONTEXT_CHARS", default))


def max_output_tokens():
    default = min(DEFAULT_OUTPUT.get(p, MAX_OUTPUT_TOKENS) for p in providers())
    return int(os.environ.get("LLM_MAX_OUTPUT_TOKENS", default))


def _is_busy(message):
    low = message.lower()
    return any(w in low for w in ("503", "529", "unavailable", "overloaded", "high demand", "internal"))


def _friendly(message, model):
    low = message.lower()
    if "credit balance" in low or "billing" in low:
        return "Your Anthropic account has no credit left. Add credit in the console under Billing, then try again."
    if _is_busy(message):
        return "The AI service is busy right now. Please wait a minute and try again."
    if "api key" in low or "api_key" in low or "authentication" in low or "401" in low:
        return "The API key was rejected. Check the key in your .env file."
    if "403" in low or "forbidden" in low or "permission" in low:
        return (
            "The service refused the request (403 Forbidden). Check the API key, "
            "or the service may not be available in your country."
        )
    if "per-day" in low or "per day" in low or "daily" in low:
        return "The free daily limit is used up. Try again tomorrow or use another provider."
    if "429" in low or "quota" in low or "resource_exhausted" in low or "rate" in low:
        return "The usage limit was reached. Wait a minute and try again, or generate fewer questions."
    if "404" in low or "not found" in low or "not_found" in low or "notfound" in low:
        return f"The model '{model}' was not found. Check the model name in your .env file."
    if "413" in low or "too large" in low or "request too big" in low:
        return "The request was too large for the free limit. Add LLM_MAX_CONTEXT_CHARS=4000 to your .env file."
    if "connection" in low or "connect" in low or "timeout" in low:
        return "Could not connect to the AI service. Check your internet connection."
    return "The AI service could not be used: " + message[:200]


def complete(prompt, system=None):
    """Send a prompt to the model and return its answer as text (JSON).

    With several providers in LLM_PROVIDER, the next one is tried when the
    current one fails (busy, no free requests left, bad key...).
    """
    _load_env()
    chain = providers()
    delays = RETRY_DELAYS if len(chain) == 1 else RETRY_DELAYS[:1]  # fail over faster
    errors = []
    for name in chain:
        started = time.monotonic()
        try:
            if name == "claude":
                text = _complete_claude(prompt, system, delays)
            elif name == "gemini":
                text = _complete_gemini(prompt, system, delays)
            else:
                text = _complete_compatible(name, prompt, system, delays)
        except LLMError as exc:
            errors.append(f"{name}: {exc}" if len(chain) > 1 else str(exc))
            continue
        last_call.update(provider=name, model=model_for(name), seconds=round(time.monotonic() - started, 1))
        return text
    if len(errors) == 1:
        raise LLMError(errors[0])
    raise LLMError("All providers failed. " + " | ".join(errors))


# ---------------------------------------------------------------- Claude
def _complete_claude(prompt, system, delays=RETRY_DELAYS):
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise LLMError(
            "No API key found. Create a file named .env in the project folder with the line "
            "ANTHROPIC_API_KEY=your-key, then restart the server."
        )
    try:
        import anthropic
    except ImportError:
        raise LLMError("The Claude library is missing. Run: python -m pip install anthropic python-dotenv")

    model = os.environ.get("CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL)
    client = anthropic.Anthropic(api_key=api_key)
    kwargs = dict(model=model, max_tokens=MAX_OUTPUT_TOKENS, messages=[{"role": "user", "content": prompt}])
    if system:
        kwargs["system"] = system

    last_message = ""
    for attempt in range(len(delays) + 1):
        try:
            response = client.messages.create(**kwargs)
            return "".join(b.text for b in response.content if getattr(b, "type", "") == "text")
        except Exception as exc:
            last_message = f"{type(exc).__name__}: {exc}"
            if _is_busy(last_message) and attempt < len(delays):
                time.sleep(delays[attempt])
                continue
            break
    raise LLMError(_friendly(last_message, model))


# ---------------------------------------------------------------- Gemini
def _complete_gemini(prompt, system, delays=RETRY_DELAYS):
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise LLMError(
            "No API key found. Create a file named .env in the project folder with the line "
            "GEMINI_API_KEY=your-key, then restart the server."
        )
    try:
        from google import genai
        from google.genai import types
    except ImportError:
        raise LLMError("The Gemini library is missing. Run: python -m pip install google-genai python-dotenv")

    models = [os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)]
    models += [m.strip() for m in os.environ.get("GEMINI_FALLBACK_MODELS", "").split(",") if m.strip()]
    client = genai.Client(api_key=api_key)
    config = types.GenerateContentConfig(
        system_instruction=system, response_mime_type="application/json", temperature=0.4
    )
    last_message, last_model = "", models[0]
    for model in models:
        last_model = model
        for attempt in range(len(delays) + 1):
            try:
                response = client.models.generate_content(model=model, contents=prompt, config=config)
                return response.text or ""
            except Exception as exc:
                last_message = str(exc)
                if _is_busy(last_message) and attempt < len(delays):
                    time.sleep(delays[attempt])
                    continue
                break
    raise LLMError(_friendly(last_message, last_model))


# --------------------------------------------- Groq, Ollama, OpenAI-compatible
def compatible_settings(name):
    default_base, key_var, model_var, default_model = COMPATIBLE[name]
    base = os.environ.get(name.upper() + "_BASE_URL", default_base).rstrip("/")
    key = os.environ.get(key_var, "") if key_var else "ollama"
    model = os.environ.get(model_var, default_model)
    return base, key, model


def _post_json(url, headers, payload, timeout):
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _complete_compatible(name, prompt, system, delays=RETRY_DELAYS):
    base, key, model = compatible_settings(name)
    key_var = COMPATIBLE[name][1]
    if key_var and not key:
        raise LLMError(
            f"No API key found. Add the line {key_var}=your-key to the .env file in the project "
            "folder, then restart the server."
        )
    if not model:
        raise LLMError("No model name set. Add the model name to the .env file (see questions/llm.py).")

    messages = ([{"role": "system", "content": system}] if system else []) + [
        {"role": "user", "content": prompt}
    ]
    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": max_output_tokens(),
        "temperature": 0.4,
        "response_format": {"type": "json_object"},
    }
    if name == "openrouter":
        extra = [m.strip() for m in os.environ.get("OPENROUTER_FALLBACK_MODELS", "").split(",") if m.strip()]
        if extra:
            payload["models"] = [model] + extra  # OpenRouter tries these in order
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key, "X-Title": "PaperForge", "User-Agent": USER_AGENT}
    timeout = 240 if name == "ollama" else 90

    last_message = ""
    for attempt in range(len(delays) + 1):
        try:
            data = _post_json(base + "/chat/completions", headers, payload, timeout)
            return data["choices"][0]["message"]["content"] or ""
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "ignore")[:300]
            last_message = f"{exc.code} {body}"
            if exc.code == 400 and "response_format" in payload and (
                "response_format" in body.lower() or "json" in body.lower()
            ):
                payload.pop("response_format")  # this model cannot force JSON: ask without it
                continue
            if exc.code in (429, 500, 502, 503, 504, 529) and attempt < len(delays):
                time.sleep(delays[attempt])
                continue
            break
        except urllib.error.URLError as exc:
            if name == "ollama":
                raise LLMError(
                    "Ollama is not running. Install it from ollama.com, start it, and make sure "
                    f"the model is downloaded (ollama pull {model})."
                )
            last_message = "connection: " + str(exc.reason)
            break
        except (KeyError, IndexError, ValueError):
            last_message = "The AI service returned an unexpected answer."
            break
    raise LLMError(_friendly(last_message, model))
