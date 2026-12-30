"""Local OCR engine interface and Tesseract implementation."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageOps

DEFAULT_WINDOWS_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


class OCREngine(Protocol):
    """Protocol for pluggable OCR engines (Tesseract in Task 1, Vision LLM in Task 2)."""

    def image_to_text(self, image: Image.Image) -> str: ...


def preprocess_for_ocr(image: Image.Image, target_min_width: int = 1600, upscale_to_width: int = 2000) -> Image.Image:
    """Normalize image mode, upscale low-res images, and apply gentle autocontrast."""
    img = ImageOps.exif_transpose(image)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        gray = background.convert("L")
    elif img.mode != "L":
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
