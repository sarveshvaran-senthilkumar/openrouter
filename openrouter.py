"""
Central LLM gateway.
- parsing/text/  -> Qwen via Ollama (or OpenRouter if TEXT_PROVIDER=openrouter)
- parsing/image/ -> local MedGemma server (or OpenRouter if IMAGE_PROVIDER=openrouter)
All backends speak the OpenAI chat format, so one SDK handles everything.
No OpenAI account or key is needed.
"""
import os
import base64
import mimetypes
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI, APIConnectionError, APIStatusError

from logger import get_logger
from parse import IMAGE_DIR, TEXT_DIR

load_dotenv()
log = get_logger("openrouter")


@dataclass
class Backend:
    name: str
    client: OpenAI
    model: str


def _build_backend(role: str) -> Backend:
    if role not in ("text", "image"):
        raise ValueError(f"Unknown role: {role}")

    provider = os.getenv(f"{role.upper()}_PROVIDER", "local").strip().lower()

    if provider == "openrouter":
        api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError(
                f"{role.upper()}_PROVIDER=openrouter but OPENROUTER_API_KEY is empty in .env"
            )
        client = OpenAI(
            base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
            api_key=api_key,
            default_headers={
                "HTTP-Referer": os.getenv("OPENROUTER_REFERER", "http://localhost"),
                "X-Title": os.getenv("OPENROUTER_APP_TITLE", "my-app"),
            },
            timeout=600,
        )
        model = os.environ[f"OPENROUTER_{role.upper()}_MODEL"]
        return Backend(f"openrouter:{role}", client, model)

    prefix = "QWEN" if role == "text" else "MEDGEMMA"
    client = OpenAI(
        base_url=os.environ[f"{prefix}_BASE_URL"],
        api_key=os.getenv(f"{prefix}_API_KEY", "EMPTY") or "EMPTY",
        timeout=600,
    )
    return Backend(f"local:{role}", client, os.environ[f"{prefix}_MODEL"])


_BACKENDS: dict[str, Backend] = {}


def get_backend(role: str) -> Backend:
    if role not in _BACKENDS:
        _BACKENDS[role] = _build_backend(role)
    return _BACKENDS[role]


def image_to_data_url(path: str) -> str:
    mime = mimetypes.guess_type(path)[0] or "image/jpeg"
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    return f"data:{mime};base64,{b64}"


def _chat(role: str, messages: list, max_tokens: int, temperature: float) -> str:
    b = get_backend(role)
    log.info("Sending request to %s (model=%s)", b.name, b.model)
    try:
        resp = b.client.chat.completions.create(
            model=b.model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
    except APIConnectionError as e:
        hint = ("Is Ollama running?" if role == "text"
                else "Is medgemma_server.py running?")
        msg = f"Cannot reach {b.client.base_url} ({b.name}). {hint}"
        log.error(msg)
        raise RuntimeError(msg) from e
    except APIStatusError as e:
        msg = (
            f"{b.name} returned HTTP {e.status_code}. "
            f"Check the model name '{b.model}' (for Ollama, run `ollama list`). "
            f"Details: {e.message}"
        )
        log.error(msg)
        raise RuntimeError(msg) from e
    log.info("Received response from %s", b.name)
    msg = resp.choices[0].message
    return msg.content or getattr(msg, "reasoning", None) or getattr(msg, "reasoning_content", None) or ""


def ask_text(
    question: str,
    system: str = "You are a helpful medical assistant.",
    max_tokens: int = 1024,
    temperature: float = 0.7,
) -> str:
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": question},
    ]
    return _chat("text", messages, max_tokens, temperature)


def ask_image(
    image_path: str,
    prompt: str,
    system: str = "You are a helpful medical imaging assistant. Do not invent details that are not visible.",
    max_tokens: int = 1024,
    temperature: float = 0.0,
) -> str:
    if not os.path.isfile(image_path):
        raise FileNotFoundError(f"Image not found: {image_path}")
    messages = [
        {"role": "system", "content": system},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": image_to_data_url(image_path)}},
            ],
        },
    ]
    return _chat("image", messages, max_tokens, temperature)


def describe(role: str) -> str:
    b = get_backend(role)
    return f"{b.name} | model={b.model} | url={b.client.base_url}"


def process_parsed_folders(
    prompt: str = "",
    text_dir: Path = TEXT_DIR,
    image_dir: Path = IMAGE_DIR,
) -> dict:
    """
    Route parsed artifacts to their dedicated LLMs:
    - parsing/text/  -> Qwen (text)
    - parsing/image/ -> MedGemma (image)
    """
    text_results = []
    image_results = []

    if text_dir.exists():
        for txt_file in sorted(text_dir.glob("*.txt")):
            content = txt_file.read_text(encoding="utf-8", errors="replace").strip()
            if not content:
                continue
            question = f"{prompt}\n\nDocument text:\n{content}" if prompt else content
            text_results.append({
                "file": str(txt_file),
                "backend": describe("text"),
                "response": ask_text(question),
            })

    img_prompt = prompt or "Analyze this medical image carefully. Describe visible findings and any abnormalities without inventing details."
    if image_dir.exists():
        for img_file in sorted(image_dir.iterdir()):
            if img_file.is_file() and not img_file.name.startswith("."):
                image_results.append({
                    "file": str(img_file),
                    "backend": describe("image"),
                    "response": ask_image(str(img_file), img_prompt),
                })

    return {
        "text_results": text_results,
        "image_results": image_results,
    }
