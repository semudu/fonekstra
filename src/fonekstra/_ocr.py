"""PDF metni çıkarma; taranmış sayfalarda işletim sisteminin OCR'ı (LLM kullanılmaz).

Önce ``fon-mcp``nin tablo korumalı hızlı çıkarımı denenir. Metin katmanı yoksa sayfalar
resme çevrilip okunur: Windows'ta yerleşik OCR, macOS'ta Vision, Linux'ta sistemde
kuruluysa Tesseract. Motor yoksa boş döner; çağıran bunu "okunamadı" sayar.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

_MIN_TEXT_CHARS = 400
_MAX_OCR_PAGES = 3
_OCR_DPI = 220

_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-Result($op, [Type]$type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
    $task.Wait() | Out-Null
    $task.Result
}
$lang = [Windows.Globalization.Language]::new('tr')
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if ($null -eq $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if ($null -eq $engine) { exit 3 }
foreach ($path in ($env:FONEKSTRA_OCR_IMAGES -split '\|')) {
    $file = Wait-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
    $stream = Wait-Result ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Wait-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Wait-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Wait-Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    foreach ($line in $result.Lines) { $line.Text }
    $stream.Dispose()
}
"""


def _ocr_windows(paths: list[Path]) -> str:
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
        env={**os.environ, "FONEKSTRA_OCR_IMAGES": "|".join(str(p) for p in paths)},
        capture_output=True,
        timeout=120,
        # Arka plan işi: pencere açmaz, diğer programlardan sonra çalışır.
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
    )
    if proc.returncode != 0:
        logger.warning("OCR çalışmadı: %s", proc.stderr.decode("utf-8", "replace")[:300])
        return ""
    return proc.stdout.decode("utf-8", "replace")


def _ocr_macos(paths: list[Path]) -> str:
    import objc
    import Vision
    from Foundation import NSURL

    lines: list[str] = []
    for path in paths:
        with objc.autorelease_pool():
            request = Vision.VNRecognizeTextRequest.alloc().init()
            request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
            request.setUsesLanguageCorrection_(True)
            # Türkçe her macOS sürümünde yok; desteklenmeyen dil istenirse istek başarısız olur.
            supported, _ = request.supportedRecognitionLanguagesAndReturnError_(None)
            languages = [lang for lang in ("tr-TR", "en-US") if lang in (supported or [])]
            if languages:
                request.setRecognitionLanguages_(languages)
            handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(
                NSURL.fileURLWithPath_(str(path)), {}
            )
            ok, error = handler.performRequests_error_([request], None)
            if not ok:
                logger.warning("OCR çalışmadı: %s", error)
                continue
            for observation in request.results() or []:
                best = observation.topCandidates_(1)
                if best:
                    lines.append(str(best[0].string()))
    return "\n".join(lines)


def _ocr_tesseract(paths: list[Path]) -> str:
    tesseract = shutil.which("tesseract")
    if tesseract is None:
        return ""
    listed = subprocess.run([tesseract, "--list-langs"], capture_output=True, timeout=30)
    available = (listed.stdout + listed.stderr).decode("utf-8", "replace").split()
    language = "tur" if "tur" in available else "eng"
    nice = shutil.which("nice")
    prefix = [nice, "-n", "10"] if nice else []
    pages = []
    for path in paths:
        proc = subprocess.run(
            [*prefix, tesseract, str(path), "stdout", "-l", language],
            capture_output=True,
            timeout=120,
        )
        if proc.returncode != 0:
            logger.warning("OCR çalışmadı: %s", proc.stderr.decode("utf-8", "replace")[:300])
            continue
        pages.append(proc.stdout.decode("utf-8", "replace"))
    return "\n".join(pages)


def _ocr_images(paths: list[Path]) -> str:
    if not paths:
        return ""
    engines = {"win32": _ocr_windows, "darwin": _ocr_macos}
    try:
        return engines.get(sys.platform, _ocr_tesseract)(paths)
    except (ImportError, OSError, subprocess.SubprocessError) as exc:
        logger.warning("OCR kullanılamıyor: %s", exc)
        return ""


def pdf_text(raw: bytes) -> tuple[str, str]:
    """PDF içeriğinden ``(metin, yöntem)`` döndürür; yöntem ``text``/``ocr``/``none``."""
    import pymupdf
    from fon_mcp._documents import extract_pdf_pages

    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp) / "notice.pdf"
        pdf.write_bytes(raw)
        text = "\n".join(extract_pdf_pages(str(pdf)))
        if len(text.strip()) >= _MIN_TEXT_CHARS:
            return text, "text"
        images = []
        with pymupdf.open(pdf) as doc:
            for i, page in enumerate(doc):
                if i >= _MAX_OCR_PAGES:
                    break
                image = Path(tmp) / f"page{i}.png"
                page.get_pixmap(dpi=_OCR_DPI).save(image)
                images.append(image)
        scanned = _ocr_images(images)
    # Metin katmanındaki damga/doldurulmuş alanlar OCR çıktısına eklenir.
    return (f"{scanned}\n{text}", "ocr") if scanned.strip() else (text, "none")
