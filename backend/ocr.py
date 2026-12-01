"""
WHAT THIS FILE DOES:
Reads the text in pictures: photos of pages, screenshots, and scanned PDFs
(PDFs whose pages are pictures with no text inside). This is called OCR,
"optical character recognition".

It uses Apple's Vision framework, the same engine as Live Text on your Mac.
That means:
  - nothing to download, and it's fast (the Mac's Neural Engine does the work),
  - everything stays on your Mac,
  - it reads printed text and most neat handwriting, in many languages.

The text it finds goes into doc_index.py like any other document, so the AI can
search it and cite page numbers.

All functions here are slow-ish (about 0.3-1 s per page) and blocking: call them
from a helper thread (asyncio.to_thread), never directly in the server's loop.
"""

from __future__ import annotations

IMAGE_TYPES = {"image/jpeg", "image/png", "image/heic", "image/heif", "image/tiff", "image/gif", "image/bmp", "image/webp"}
PDF_RENDER_SCALE = 2.5  # PDF pages are drawn at ~180 dpi before reading: sharp enough for small print


def available() -> bool:
    try:
        import Vision  # noqa: F401  (pyobjc-framework-Vision, macOS only)
        return True
    except Exception:
        return False


def is_image(mime: str | None) -> bool:
    return (mime or "") in IMAGE_TYPES


# ---------------------------------------------------------------------------
# Reading text from one picture
# ---------------------------------------------------------------------------

def _read_cgimage(cgimage, orientation: int = 1) -> str:
    """Run Live Text on one picture. Returns its text, line by line, top to bottom."""
    import Vision

    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    request.setUsesLanguageCorrection_(True)
    if hasattr(request, "setAutomaticallyDetectsLanguage_"):
        request.setAutomaticallyDetectsLanguage_(True)
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_orientation_options_(cgimage, orientation, None)
    ok, error = handler.performRequests_error_([request], None)
    if not ok:
        raise RuntimeError(f"Live Text couldn't read this picture: {error}")
    lines = []
    for obs in request.results() or []:
        best = obs.topCandidates_(1)
        if best:
            box = obs.boundingBox()  # 0..1, origin at the BOTTOM left
            lines.append((box.origin.y + box.size.height, box.origin.x, str(best[0].string())))
    return _reading_order(lines)


def _reading_order(lines: list[tuple[float, float, str]]) -> str:
    """Put recognized lines in reading order: top to bottom, and left to right for
    pieces on the same row (Vision returns them roughly, not exactly, in order)."""
    lines.sort(key=lambda l: (-round(l[0], 2), l[1]))
    rows: list[list[tuple[float, float, str]]] = []
    for line in lines:
        if rows and abs(rows[-1][0][0] - line[0]) < 0.008:
            rows[-1].append(line)
        else:
            rows.append([line])
    return "\n".join("  ".join(t for _, _, t in sorted(row, key=lambda l: l[1])) for row in rows).strip()


def image_text(data: bytes) -> str:
    """The text in a photo or screenshot (JPEG, PNG, HEIC...). Respects the photo's
    rotation (a phone photo taken sideways is read the right way up)."""
    import Quartz
    from Foundation import NSData

    source = Quartz.CGImageSourceCreateWithData(NSData.dataWithBytes_length_(data, len(data)), None)
    if source is None or Quartz.CGImageSourceGetCount(source) == 0:
        raise ValueError("This picture couldn't be opened.")
    cgimage = Quartz.CGImageSourceCreateImageAtIndex(source, 0, None)
    props = Quartz.CGImageSourceCopyPropertiesAtIndex(source, 0, None) or {}
    orientation = int(props.get("Orientation", 1) or 1)
    return _read_cgimage(cgimage, orientation)


# ---------------------------------------------------------------------------
# Reading text from a scanned PDF, page by page
# ---------------------------------------------------------------------------

def _render_pdf_page(page, scale: float):
    """Draw one PDF page into a white picture, `scale` times its normal size."""
    import Quartz

    box = Quartz.CGPDFPageGetBoxRect(page, Quartz.kCGPDFCropBox)
    rotation = Quartz.CGPDFPageGetRotationAngle(page) % 360
    w, h = box.size.width, box.size.height
    if rotation in (90, 270):
        w, h = h, w
    width, height = max(1, int(w * scale)), max(1, int(h * scale))
    space = Quartz.CGColorSpaceCreateDeviceRGB()
    ctx = Quartz.CGBitmapContextCreate(None, width, height, 8, 0, space, Quartz.kCGImageAlphaNoneSkipLast)
    Quartz.CGContextSetRGBFillColor(ctx, 1, 1, 1, 1)
    Quartz.CGContextFillRect(ctx, Quartz.CGRectMake(0, 0, width, height))
    Quartz.CGContextScaleCTM(ctx, scale, scale)
    # Fits the page (and its rotation) into the picture.
    transform = Quartz.CGPDFPageGetDrawingTransform(page, Quartz.kCGPDFCropBox, Quartz.CGRectMake(0, 0, w, h), 0, True)
    Quartz.CGContextConcatCTM(ctx, transform)
    Quartz.CGContextDrawPDFPage(ctx, page)
    return Quartz.CGBitmapContextCreateImage(ctx)


def pdf_page_count(data: bytes) -> int:
    import Quartz

    doc = _open_pdf(data)
    return Quartz.CGPDFDocumentGetNumberOfPages(doc)


def _open_pdf(data: bytes):
    import Quartz
    from Foundation import NSData

    provider = Quartz.CGDataProviderCreateWithCFData(NSData.dataWithBytes_length_(data, len(data)))
    doc = Quartz.CGPDFDocumentCreateWithProvider(provider)
    if doc is None:
        raise ValueError("This PDF couldn't be opened.")
    return doc


def pdf_pages_text(data: bytes, on_page=None) -> list[tuple[int, str]]:
    """Read every page of a scanned PDF with Live Text. Returns [(page number, text)].
    on_page(n, total) is called after each page, for a progress bar."""
    import objc
    import Quartz

    doc = _open_pdf(data)
    total = Quartz.CGPDFDocumentGetNumberOfPages(doc)
    pages = []
    for n in range(1, total + 1):
        with objc.autorelease_pool():  # free each page's picture before the next (big scans)
            page = Quartz.CGPDFDocumentGetPage(doc, n)
            try:
                text = _read_cgimage(_render_pdf_page(page, PDF_RENDER_SCALE)) if page else ""
            except Exception:
                text = ""  # one unreadable page shouldn't stop the rest
        pages.append((n, text))
        if on_page:
            on_page(n, total)
    return pages
