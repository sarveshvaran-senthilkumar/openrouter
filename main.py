"""
FastAPI Swagger UI entry point (port 8000).

Flow:
1. User uploads a document (.pdf, .docx, .txt, .md, or image) via Swagger UI (/docs).
2. parse.py (raw Python, no LLM) extracts text -> parsing/text/ and images -> parsing/image/.
3. openrouter.py routes parsing/text/ -> Qwen and parsing/image/ -> MedGemma.
"""
from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from logger import get_logger
from openrouter import ask_text, describe, process_parsed_folders
from parse import parse_document

log = get_logger("main")

app = FastAPI(
    title="Document Parser & Dual-LLM Gateway",
    description="Raw Python document parsing (text -> Qwen, image -> MedGemma)",
)


@app.get("/health")
def health():
    log.info("Health check requested")
    return {
        "text_backend": describe("text"),
        "image_backend": describe("image"),
    }


@app.post("/analyze")
async def analyze_document(
    file: UploadFile = File(...),
    prompt: str = Form(default=""),
):
    """Upload a document or image; parse it into parsing/text & parsing/image and route to Qwen & MedGemma."""
    log.info("POST /analyze received file='%s'", file.filename)
    data = await file.read()
    try:
        parsed = parse_document(file.filename or "upload", data, clear_existing=True)
    except (ValueError, RuntimeError) as e:
        log.error("Parsing failed for '%s': %s", file.filename, e)
        raise HTTPException(status_code=400, detail=str(e)) from e

    try:
        results = process_parsed_folders(prompt=prompt.strip())
    except RuntimeError as e:
        log.error("LLM routing failed for '%s': %s", file.filename, e)
        raise HTTPException(status_code=502, detail=str(e)) from e

    log.info("POST /analyze completed for '%s'", file.filename)
    return {
        "filename": file.filename,
        "parsed": parsed,
        "results": results,
    }


@app.post("/ask")
def ask_only(prompt: str = Form(...)):
    """Send a text-only question directly to Qwen."""
    log.info("POST /ask received prompt (len=%d)", len(prompt))
    try:
        return {
            "backend": describe("text"),
            "response": ask_text(prompt),
        }
    except RuntimeError as e:
        log.error("POST /ask failed: %s", e)
        raise HTTPException(status_code=502, detail=str(e)) from e


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
