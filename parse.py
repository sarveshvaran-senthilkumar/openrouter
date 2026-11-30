"""
Raw Python document parser (no LLM involvement).

Extracts text and images from uploaded documents and stores them in:
- parsing/image/  -> routed to MedGemma
- parsing/text/   -> routed to Qwen
"""
import io
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from logger import get_logger

log = get_logger("parse")

BASE_DIR = Path(__file__).resolve().parent
PARSING_DIR = BASE_DIR / "parsing"
IMAGE_DIR = PARSING_DIR / "image"
TEXT_DIR = PARSING_DIR / "text"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".log"}


def ensure_dirs(clear_existing: bool = False) -> None:
    """Create parsing/image and parsing/text folders, optionally clearing old files."""
    for folder in (IMAGE_DIR, TEXT_DIR):
        folder.mkdir(parents=True, exist_ok=True)
        if clear_existing:
            for item in folder.iterdir():
                if item.is_file() and not item.name.startswith("."):
                    item.unlink()


def _extract_docx(stem: str, data: bytes) -> tuple[list[str], list[str]]:
    """Extract text and embedded media from a .docx archive using stdlib only."""
    text_files: list[str] = []
    image_files: list[str] = []

    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        if "word/document.xml" in zf.namelist():
            root = ET.fromstring(zf.read("word/document.xml"))
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            paragraphs = []
            for p in root.findall(".//w:p", ns):
                runs = [t.text for t in p.findall(".//w:t", ns) if t.text]
                if runs:
                    paragraphs.append("".join(runs))
            text = "\n".join(paragraphs).strip()
            if text:
                out = TEXT_DIR / f"{stem}.txt"
                out.write_text(text, encoding="utf-8")
                text_files.append(str(out))

        for member in zf.namelist():
            if member.startswith("word/media/") and not member.endswith("/"):
                media_name = Path(member).name
                if Path(media_name).suffix.lower() in IMAGE_EXTS:
                    out = IMAGE_DIR / f"{stem}_{media_name}"
                    out.write_bytes(zf.read(member))
                    image_files.append(str(out))

    return text_files, image_files


def _extract_pdf(stem: str, data: bytes) -> tuple[list[str], list[str]]:
    """Extract text and embedded images from a .pdf file using PyMuPDF."""
    try:
        import pymupdf
    except ImportError as e:
        raise RuntimeError(
            "PDF parsing requires PyMuPDF. Install it in venv: pip install pymupdf"
        ) from e

    text_files: list[str] = []
    image_files: list[str] = []

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages_text = [page.get_text("text").strip() for page in doc]
        full_text = "\n\n".join(t for t in pages_text if t)
        if full_text:
            out = TEXT_DIR / f"{stem}.txt"
            out.write_text(full_text, encoding="utf-8")
            text_files.append(str(out))

        seen_xrefs: set[int] = set()
        for page_idx, page in enumerate(doc, start=1):
            for img_idx, img_info in enumerate(page.get_images(full=True), start=1):
                xref = img_info[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                extracted = doc.extract_image(xref)
                ext = extracted.get("ext", "png").lower()
                out = IMAGE_DIR / f"{stem}_p{page_idx}_{img_idx}.{ext}"
                out.write_bytes(extracted["image"])
                image_files.append(str(out))

    return text_files, image_files


def parse_document(
    filename: str,
    data: bytes,
    clear_existing: bool = True,
) -> dict[str, list[str]]:
    """
    Parse an uploaded document into parsing/text/ and parsing/image/.

    Returns:
        {"text_files": [...], "image_files": [...]}
    """
    ensure_dirs(clear_existing=clear_existing)

    safe_name = Path(filename or "upload.txt").name
    stem = Path(safe_name).stem or "document"
    ext = Path(safe_name).suffix.lower()

    text_files: list[str] = []
    image_files: list[str] = []

    if ext in IMAGE_EXTS:
        out = IMAGE_DIR / safe_name
        out.write_bytes(data)
        image_files.append(str(out))
    elif ext in TEXT_EXTS:
        text = data.decode("utf-8", errors="replace").strip()
        if text:
            out = TEXT_DIR / f"{stem}.txt"
            out.write_text(text, encoding="utf-8")
            text_files.append(str(out))
    elif ext == ".docx":
        text_files, image_files = _extract_docx(stem, data)
    elif ext == ".pdf":
        text_files, image_files = _extract_pdf(stem, data)
    else:
        log.error("Unsupported file type '%s' for file '%s'", ext, safe_name)
        raise ValueError(
            f"Unsupported file type '{ext}'. Supported: "
            f"{sorted(IMAGE_EXTS | TEXT_EXTS | {'.pdf', '.docx'})}"
        )

    log.info(
        "Parsed '%s' -> text_files=%d, image_files=%d",
        safe_name,
        len(text_files),
        len(image_files),
    )
    return {
        "text_files": sorted(text_files),
        "image_files": sorted(image_files),
    }
