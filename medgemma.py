import os
import io
import re
import time
import uuid
import base64
import threading

import torch
from PIL import Image
from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel
from transformers import AutoProcessor, AutoModelForImageTextToText

load_dotenv()

MODEL_PATH = os.getenv("MEDGEMMA_MODEL_PATH", r"C:\Users\Serveshwaran\medgemma-1.5-4b-it")
MODEL_NAME = os.getenv("MEDGEMMA_MODEL", "medgemma-1.5-4b-it")
PORT = int(os.getenv("MEDGEMMA_PORT", "8001"))

# ---- dtype / device (same logic as your original script) ----
if torch.cuda.is_available():
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    device_map = "auto"
else:
    # Optional: set MEDGEMMA_CPU_DTYPE=bfloat16 in .env to halve RAM use
    dtype = torch.bfloat16 if os.getenv("MEDGEMMA_CPU_DTYPE", "float32") == "bfloat16" else torch.float32
    device_map = "cpu"

print(f"Loading MedGemma from {MODEL_PATH} (dtype={dtype}, device={device_map}) ...")
processor = AutoProcessor.from_pretrained(MODEL_PATH)
model = AutoModelForImageTextToText.from_pretrained(
    MODEL_PATH, torch_dtype=dtype, device_map=device_map
)
model.eval()
print("Model loaded.")

lock = threading.Lock()  # one generation at a time
app = FastAPI(title="MedGemma OpenAI-compatible server")


class ChatRequest(BaseModel):
    model: str | None = None
    messages: list[dict]
    max_tokens: int | None = 256
    temperature: float | None = 0.0


def data_url_to_image(url: str) -> Image.Image:
    b64 = re.sub(r"^data:.*?;base64,", "", url)
    return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")


def to_hf_messages(messages: list[dict]) -> list[dict]:
    """Convert OpenAI-style messages to the format MedGemma's processor expects."""
    out = []
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        parts = []
        for p in content:
            if p["type"] == "text":
                parts.append({"type": "text", "text": p["text"]})
            elif p["type"] == "image_url":
                parts.append({"type": "image", "image": data_url_to_image(p["image_url"]["url"])})
        out.append({"role": m["role"], "content": parts})
    return out


@app.get("/v1/models")
def list_models():
    return {"object": "list", "data": [{"id": MODEL_NAME, "object": "model"}]}


@app.post("/v1/chat/completions")
def chat_completions(req: ChatRequest):
    inputs = processor.apply_chat_template(
        to_hf_messages(req.messages),
        add_generation_prompt=True,
        tokenize=True,
        return_dict=True,
        return_tensors="pt",
    ).to(model.device)

    if "pixel_values" in inputs:
        inputs["pixel_values"] = inputs["pixel_values"].to(dtype)

    gen_kwargs = {"max_new_tokens": req.max_tokens or 256}
    if req.temperature and req.temperature > 0:
        gen_kwargs.update(do_sample=True, temperature=req.temperature)
    else:
        gen_kwargs.update(do_sample=False)

    with lock, torch.inference_mode():
        output = model.generate(**inputs, **gen_kwargs)

    input_len = inputs["input_ids"].shape[-1]
    generated = output[0][input_len:]
    text = processor.decode(generated, skip_special_tokens=True)

    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": MODEL_NAME,
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": text},
            "finish_reason": "stop",
        }],
        "usage": {
            "prompt_tokens": int(input_len),
            "completion_tokens": int(len(generated)),
            "total_tokens": int(input_len + len(generated)),
        },
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=PORT)