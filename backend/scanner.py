"""
WHAT THIS FILE DOES:
The document scanner: turns photos of pages (taken with your phone, AirDropped
to the Mac) into one clean PDF.

For each photo, in order:
  1. turn it the right way up (phones save sideways photos with a "rotation" note),
  2. find the page's four corners (Apple's Vision framework, the same engine
     as the iPhone's Notes scanner),
  3. straighten it: stretch the page so it's a flat rectangle, cutting off the
     table or background around it,
  4. clean it up: whiter background, crisper text (Core Image's document enhancer),
  5. add it as one page of the PDF (JPEG-compressed, so the file stays small).

The finished PDF is then read with Live Text (ocr.py, through doc_index.py) so the
AI can search it and cite page numbers, like any other PDF.

Everything runs on your Mac. It's blocking (about 0.5 s per photo): call it from
a helper thread.
"""

from __future__ import annotations

PAGE_WIDTH = 612.0       # points: US Letter / A4 width, so pages look normal in Preview
JPEG_QUALITY = 0.72      # good for text, small files
MAX_SIDE = 2600          # pixels: bigger photos are shrunk first (plenty for reading)
MIN_PAGE_AREA = 0.15     # a detected "page" smaller than 15% of the photo is probably wrong: keep the whole photo


def _ci_image(data: bytes):
    """Open a photo as a Core Image picture, turned the right way up."""
    import Quartz
    from Foundation import NSData

    nsdata = NSData.dataWithBytes_length_(data, len(data))
    image = Quartz.CIImage.imageWithData_(nsdata)
    if image is None:
        raise ValueError("This picture couldn't be opened.")
    source = Quartz.CGImageSourceCreateWithData(nsdata, None)
    props = Quartz.CGImageSourceCopyPropertiesAtIndex(source, 0, None) if source else None
    orientation = int((props or {}).get("Orientation", 1) or 1)
    if orientation != 1:
        image = image.imageByApplyingCGOrientation_(orientation)
    # Move the picture so its corner is at (0, 0) (rotation can shift it).
    extent = image.extent()
    image = image.imageByApplyingTransform_(Quartz.CGAffineTransformMakeTranslation(-extent.origin.x, -extent.origin.y))
    # Shrink very big photos (a 48-megapixel photo is far more than reading needs).
    longest = max(extent.size.width, extent.size.height)
    if longest > MAX_SIDE:
        s = MAX_SIDE / longest
        image = image.imageByApplyingTransform_(Quartz.CGAffineTransformMakeScale(s, s))
    return image


def _find_page(image):
    """The page's four corners in the photo (in pixels), or None if no page was found."""
    import Vision

    request = Vision.VNDetectDocumentSegmentationRequest.alloc().init()
    handler = Vision.VNImageRequestHandler.alloc().initWithCIImage_options_(image, None)
    ok, _ = handler.performRequests_error_([request], None)
    results = request.results() if ok else None
    if not results:
        return None
    page = results[0]
    w, h = image.extent().size.width, image.extent().size.height
    corners = {name: getattr(page, name)() for name in ("topLeft", "topRight", "bottomLeft", "bottomRight")}
    # How much of the photo the page covers (shoelace formula on the 4 corners, in 0..1 units).
    pts = [corners["topLeft"], corners["topRight"], corners["bottomRight"], corners["bottomLeft"]]
    area = abs(sum(a.x * b.y - b.x * a.y for a, b in zip(pts, pts[1:] + pts[:1]))) / 2
    if area < MIN_PAGE_AREA or page.confidence() < 0.5:
        return None
    return {name: (p.x * w, p.y * h) for name, p in corners.items()}


def _straighten(image, corners):
    import Quartz

    f = Quartz.CIFilter.filterWithName_("CIPerspectiveCorrection")
    f.setValue_forKey_(image, "inputImage")
    for name, key in (("topLeft", "inputTopLeft"), ("topRight", "inputTopRight"),
                      ("bottomLeft", "inputBottomLeft"), ("bottomRight", "inputBottomRight")):
        f.setValue_forKey_(Quartz.CIVector.vectorWithX_Y_(*corners[name]), key)
    return f.outputImage()


def _enhance(image):
    """Whiter paper, darker text. Skipped quietly if this Mac's Core Image lacks the filter."""
    import Quartz

    f = Quartz.CIFilter.filterWithName_("CIDocumentEnhancer")
    if f is None:
        return image
    f.setValue_forKey_(image, "inputImage")
    return f.outputImage() or image


def scan_to_pdf(photos: list[bytes], straighten: bool = True) -> tuple[bytes, list[dict]]:
    """Photos of pages -> one PDF (bytes). Also returns, per photo, what happened:
    {"straightened": bool}. Pages are in the order given."""
    import objc
    import Quartz
    from Foundation import NSMutableData

    if not photos:
        raise ValueError("Add at least one photo.")
    out = NSMutableData.data()
    consumer = Quartz.CGDataConsumerCreateWithCFData(out)
    pdf = Quartz.CGPDFContextCreate(consumer, None, {Quartz.kCGPDFContextCreator: "Lemur scanner"})
    ci = Quartz.CIContext.contextWithOptions_(None)
    report = []
    for data in photos:
        with objc.autorelease_pool():
            image = _ci_image(data)
            corners = _find_page(image) if straighten else None
            if corners:
                image = _straighten(image, corners)
            image = _enhance(image)
            extent = image.extent()
            # Compress to JPEG, then draw that into the page (keeps the PDF small).
            space = Quartz.CGColorSpaceCreateDeviceRGB()
            jpeg = ci.JPEGRepresentationOfImage_colorSpace_options_(
                image, space, {Quartz.kCGImageDestinationLossyCompressionQuality: JPEG_QUALITY}
            )
            src = Quartz.CGImageSourceCreateWithData(jpeg, None)
            cg = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
            height = PAGE_WIDTH * extent.size.height / max(extent.size.width, 1)
            box = Quartz.CGRectMake(0, 0, PAGE_WIDTH, height)
            Quartz.CGContextBeginPage(pdf, box)  # each page sized to its photo's shape
            Quartz.CGContextDrawImage(pdf, box, cg)
            Quartz.CGContextEndPage(pdf)
            report.append({"straightened": bool(corners)})
    Quartz.CGPDFContextClose(pdf)
    del pdf
    return bytes(out), report
