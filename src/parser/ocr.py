"""Local OCR engine interface, Tesseract baseline, and Ollama Vision LLM backend."""

from __future__ import annotations

import base64
import io
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import requests
from PIL import Image, ImageOps

if TYPE_CHECKING:
    from src.config import Settings

DEFAULT_WINDOWS_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")

VISION_OCR_PROMPT = (
    "You are a precise OCR transcription engine for English resumes.\n"
    "Transcribe ALL visible text from this resume image verbatim in natural reading order.\n"
    "For two-column layouts, read the full header first, then the entire left column "
    "top-to-bottom, then the entire right column top-to-bottom.\n"
    "Preserve EXACT spelling, capitalization, email addresses (especially '@' and dots), "
    "phone numbers, URLs, dates, GPA, skills, certifications, and bullet points.\n"
    "Output ONLY the raw transcribed plain text. Do NOT summarize, explain, invent text, "
    "or wrap the output in markdown code fences."
)


class OCREngine(Protocol):
    """Protocol for pluggable OCR engines (Tesseract in Task 1, Vision LLM in Task 2)."""

    def image_to_text(self, image: Image.Image) -> str: ...


def _composite_alpha_to_white(image: Image.Image) -> Image.Image:
    """Flatten transparent images onto a white RGB background."""
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        return background
    return image


def preprocess_for_ocr(image: Image.Image, target_min_width: int = 1600, upscale_to_width: int = 2000) -> Image.Image:
    """Normalize image mode, upscale low-res images, and apply gentle autocontrast."""
    img = _composite_alpha_to_white(ImageOps.exif_transpose(image))
    if img.mode != "L":
        gray = img.convert("L")
    else:
        gray = img

    # Upscale low-resolution resume screenshots/images (~60-75 DPI) to ~250-300 DPI equivalent
    # so Tesseract can distinguish small glyphs (e.g. '@', digits, dots).
    if 100 <= gray.width < target_min_width and gray.height >= 100:
        scale = upscale_to_width / gray.width
        new_size = (round(gray.width * scale), round(gray.height * scale))
        gray = gray.resize(new_size, Image.Resampling.LANCZOS)

    # Gentle autocontrast improves faint scans without harsh binarization artifacts.
    if gray.width >= 100 and gray.height >= 100:
        gray = ImageOps.autocontrast(gray, cutoff=0.5)
    return gray


def preprocess_for_vision_ocr(image: Image.Image, max_side: int = 1600) -> Image.Image:
    """Prepare an RGB image for a local Vision LLM, downscaling only if larger than max_side."""
    img = _composite_alpha_to_white(ImageOps.exif_transpose(image))
    if img.mode != "RGB":
        img = img.convert("RGB")

    longest = max(img.width, img.height)
    if max_side > 0 and longest > max_side:
        scale = max_side / longest
        new_size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
        img = img.resize(new_size, Image.Resampling.LANCZOS)
    return img


def encode_image_png_base64(image: Image.Image) -> str:
    """Encode a PIL Image as a PNG base64 string for Ollama's vision API."""
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _strip_outer_code_fence(text: str) -> str:
    """Strip a single outer markdown code fence if the VLM adds one."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            return "\n".join(lines[1:-1]).strip()
    return cleaned


def resolve_tesseract_cmd(configured_cmd: str | None = None) -> str | None:
    """Resolve Tesseract executable path from config, PATH, or default Windows location."""
    if configured_cmd:
        candidate = Path(configured_cmd)
        if candidate.exists():
            return str(candidate)
        return configured_cmd

    found = shutil.which("tesseract")
    if found:
        return found

    if DEFAULT_WINDOWS_TESSERACT.exists():
        return str(DEFAULT_WINDOWS_TESSERACT)
    return None


class TesseractOCR:
    """Task 1 baseline local OCR engine backed by pytesseract."""

    backend_name: str = "tesseract"
    model: str | None = None

    def __init__(
        self,
        tesseract_cmd: str | None = None,
        lang: str = "eng",
        config: str = "--oem 3 --psm 3",
    ) -> None:
        import pytesseract

        self._pytesseract = pytesseract
        self.lang = lang
        self.config = config
        self.tesseract_cmd = resolve_tesseract_cmd(tesseract_cmd)
        if self.tesseract_cmd:
            self._pytesseract.pytesseract.tesseract_cmd = self.tesseract_cmd

    def ensure_available(self) -> None:
        """Fail fast with an actionable error message if Tesseract is unavailable."""
        if not self.tesseract_cmd:
            raise RuntimeError(
                "Tesseract OCR binary not found. Install Tesseract (e.g. `apt-get install -y "
                "tesseract-ocr` on Linux/Docker, or install Tesseract-OCR on Windows) and set "
                "TESSERACT_CMD in .env if it is not on PATH."
            )
        try:
            self._pytesseract.get_tesseract_version()
        except Exception as exc:
            raise RuntimeError(
                f"Failed to run Tesseract OCR at '{self.tesseract_cmd}': {exc}. "
                "Verify TESSERACT_CMD in .env or add tesseract to PATH."
            ) from exc

    def image_to_text(self, image: Image.Image) -> str:
        """Run Tesseract OCR on a PIL Image after safe preprocessing."""
        self.ensure_available()
        processed = preprocess_for_ocr(image)
        text = self._pytesseract.image_to_string(
            processed,
            lang=self.lang,
            config=self.config,
        )
        return (text or "").strip()


class VisionOllamaOCR:
    """Task 2 local Vision LLM OCR engine backed by Ollama `/api/generate`."""

    backend_name: str = "vision"

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen3-vl:2b",
        timeout: int = 300,
        max_side: int = 1600,
        num_ctx: int = 4096,
        num_predict: int = 2048,
        keep_alive: str = "10m",
        prompt: str = VISION_OCR_PROMPT,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_side = max_side
        self.num_ctx = num_ctx
        self.num_predict = num_predict
        self.keep_alive = keep_alive
        self.prompt = prompt
        self._available_checked = False

    def ensure_available(self) -> None:
        """Verify Ollama is reachable and the configured vision model is pulled locally."""
        if self._available_checked:
            return

        tags_url = f"{self.base_url}/api/tags"
        try:
            resp = requests.get(tags_url, timeout=min(10, self.timeout))
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise RuntimeError(
                f"Cannot reach Ollama server at {self.base_url}: {exc}. "
                "Start Ollama (`ollama serve`) and verify OLLAMA_BASE_URL in .env."
            ) from exc

        try:
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", []) if isinstance(m, dict)]
        except ValueError as exc:
            raise RuntimeError(
                f"Unexpected non-JSON response from Ollama at {tags_url}."
            ) from exc

        target = self.model
        matched = any(
            name == target or (":" not in target and name.startswith(f"{target}:"))
            for name in models
        )
        if not matched:
            available = ", ".join(models) if models else "<none>"
            raise RuntimeError(
                f"Vision OCR model '{target}' not found at {self.base_url}. "
                f"Available models: {available}. "
                f"Run `ollama pull {target}` or update VISION_OCR_MODEL in .env."
            )
        self._available_checked = True

    def image_to_text(self, image: Image.Image) -> str:
        """Transcribe a resume page image verbatim via local Ollama Vision API."""
        self.ensure_available()
        prepared = preprocess_for_vision_ocr(image, max_side=self.max_side)
        image_b64 = encode_image_png_base64(prepared)

        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": self.prompt,
            "images": [image_b64],
            "stream": False,
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": 0,
                "num_ctx": self.num_ctx,
                "num_predict": self.num_predict,
            },
        }
        try:
            resp = requests.post(url, json=payload, timeout=self.timeout)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise RuntimeError(
                f"Ollama Vision OCR request failed for model '{self.model}' at {self.base_url}: {exc}"
            ) from exc

        try:
            body = resp.json()
        except ValueError as exc:
            raise RuntimeError(
                f"Unexpected non-JSON response from Ollama Vision API at {url}."
            ) from exc

        raw_text = body.get("response", "")
        if not isinstance(raw_text, str):
            return ""
        return _strip_outer_code_fence(raw_text)


def create_ocr_engine(settings: Settings) -> OCREngine:
    """Instantiate the configured local OCR engine (default: TesseractOCR)."""
    if settings.ocr_backend == "vision":
        return VisionOllamaOCR(
            base_url=settings.ollama_base_url,
            model=settings.vision_ocr_model,
            timeout=settings.ollama_timeout,
            max_side=settings.vision_ocr_max_side,
        )
    return TesseractOCR(tesseract_cmd=settings.tesseract_cmd)
