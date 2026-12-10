import io
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Set, Tuple

import pymupdf
from PIL import Image, ImageStat

from app.schemas.document import ImageItem

logger = logging.getLogger(__name__)

MIN_IMAGE_DIMENSION_PX = 16
MIN_STANDALONE_RASTER_PX = 32
MIN_COMPOSITE_DIAGRAM_PT = (55.0, 40.0)

_FIGURE_CAPTION_RE = re.compile(
    r"^\s*((?:Exhibit|Figure|Fig\.?|Diagram|Photo|Plate|Chart|Image)\s+[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*)\b",
    re.IGNORECASE,
)


@dataclass
class _CaptionAnchor:
    label: str
    full_text: str
    bbox: List[float]


@dataclass
class _VisualPrimitive:
    bbox: List[float]
    kind: str  # "raster" or "vector"
    anchor_idx: Optional[int] = None
    xref: Optional[int] = None
    image_bytes: Optional[bytes] = None
    width: int = 0
    height: int = 0
    orig_ext: str = "png"


@dataclass
class _FigureCluster:
    primitives: List[_VisualPrimitive] = field(default_factory=list)
    bbox: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])
    anchor_idx: Optional[int] = None


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _boxes_overlap_or_near(
    a: List[float], b: List[float], gap_x: float = 30.0, gap_y: float = 24.0
) -> bool:
    return not (
        a[2] + gap_x < b[0]
        or b[2] + gap_x < a[0]
        or a[3] + gap_y < b[1]
        or b[3] + gap_y < a[1]
    )


def _rect_inside_any(box: List[float], targets: List[List[float]], pad: float = 4.0) -> bool:
    bx0, by0, bx1, by1 = box
    cx = (bx0 + bx1) * 0.5
    cy = (by0 + by1) * 0.5
    for t in targets:
        if len(t) != 4:
            continue
        if (t[0] - pad) <= cx <= (t[2] + pad) and (t[1] - pad) <= cy <= (t[3] + pad):
            return True
    return False


def _bbox_iou(a: List[float], b: List[float]) -> float:
    x0 = max(a[0], b[0])
    y0 = max(a[1], b[1])
    x1 = min(a[2], b[2])
    y1 = min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    area_a = max(1.0, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1.0, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / max(1.0, area_a + area_b - inter)


def _is_low_variance_tiny_artifact(pil_img: Image.Image) -> bool:
    """Filter tiny artifacts as well as solid-black, blank white, or single-color fill boxes."""
    w, h = pil_img.size
    if w < MIN_STANDALONE_RASTER_PX or h < MIN_STANDALONE_RASTER_PX:
        return True
    gray = pil_img.convert("L")
    stat = ImageStat.Stat(gray)
    stddev = float(stat.stddev[0])
    mean = float(stat.mean[0])
    # Solid uniform color (black, white, gray bar) carries no diagram/photo information
    if stddev < 4.5:
        return True
    # Near-black rectangular masks with minor compression noise
    if mean < 18.0 and stddev < 14.0:
        return True
    # Wide thin separator/border strips
    if min(w, h) <= 45 and max(w, h) / max(1, min(w, h)) >= 8.0 and stddev < 18.0:
        return True
    return False


def _extract_raster_bytes_with_smask(
    doc: pymupdf.Document,
    xref: int,
    smask_xref: int,
) -> Optional[Tuple[bytes, str, int, int]]:
    """Extract embedded raster bytes, compositing any PDF /SMask alpha channel onto white."""
    if smask_xref > 0:
        base_pix = pymupdf.Pixmap(doc, xref)
        if base_pix.colorspace is None or base_pix.colorspace.n != 3:
            base_pix = pymupdf.Pixmap(pymupdf.csRGB, base_pix)
        elif base_pix.alpha:
            base_pix = pymupdf.Pixmap(base_pix, 0)

        mask_pix = pymupdf.Pixmap(doc, smask_xref)
        if mask_pix.colorspace is not None and mask_pix.colorspace.n > 1:
            mask_pix = pymupdf.Pixmap(pymupdf.csGRAY, mask_pix)

        base_rgb = Image.frombytes("RGB", (base_pix.width, base_pix.height), base_pix.samples)
        alpha_l = Image.frombytes("L", (mask_pix.width, mask_pix.height), mask_pix.samples)
        if alpha_l.size != base_rgb.size:
            alpha_l = alpha_l.resize(base_rgb.size, Image.Resampling.BILINEAR)

        canvas = Image.new("RGB", base_rgb.size, (255, 255, 255))
        canvas.paste(base_rgb, mask=alpha_l)
        buf = io.BytesIO()
        canvas.save(buf, format="PNG")
        return buf.getvalue(), "png", canvas.width, canvas.height

    extracted = doc.extract_image(xref)
    if not extracted or not extracted.get("image"):
        return None
    image_bytes: bytes = extracted["image"]
    orig_ext = str(extracted.get("ext", "png")).lower()
    with Image.open(io.BytesIO(image_bytes)) as probe:
        probe.verify()
    with Image.open(io.BytesIO(image_bytes)) as pil_img:
        width, height = pil_img.size
        if pil_img.mode in ("RGBA", "LA", "PA"):
            rgba = pil_img.convert("RGBA")
            canvas = Image.new("RGB", rgba.size, (255, 255, 255))
            canvas.paste(rgba, mask=rgba.split()[-1])
            buf = io.BytesIO()
            canvas.save(buf, format="PNG")
            return buf.getvalue(), "png", canvas.width, canvas.height
        if pil_img.mode == "CMYK":
            rgb = pil_img.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="PNG")
            return buf.getvalue(), "png", rgb.width, rgb.height
    return image_bytes, orig_ext, width, height


def _assign_caption_anchor(
    box: List[float],
    anchors: List[_CaptionAnchor],
) -> Optional[int]:
    """Find the closest compatible figure caption anchor for a visual primitive."""
    if not anchors:
        return None

    px0, py0, px1, py1 = box
    best_idx: Optional[int] = None
    best_score = 1e9

    for idx, anc in enumerate(anchors):
        ax0, ay0, ax1, ay1 = anc.bbox
        # Prefer captions directly above (within 310pt) over captions below (+140 penalty)
        if ay1 <= py0 + 18.0:
            dy = max(0.0, py0 - ay1)
            if dy > 310.0:
                continue
        elif ay0 >= py1 - 12.0:
            dy = max(0.0, ay0 - py1) + 140.0
            if dy > 215.0:
                continue
        else:
            continue

        # Horizontal proximity bonus for side-by-side diagrams
        h_inter = max(0.0, min(px1, ax1) - max(px0, ax0))
        h_penalty = 0.0 if h_inter > 0 else min(abs(px0 - ax1), abs(ax0 - px1)) * 0.6
        score = dy + h_penalty
        if score < best_score:
            best_score = score
            best_idx = idx

    return best_idx


def _prose_or_table_separates(
    box_a: List[float],
    box_b: List[float],
    table_bboxes: List[List[float]],
    prose_blocks: List[List[float]],
) -> bool:
    """Return True if a table or wide prose paragraph sits cleanly between two visual boxes."""
    y_top = min(box_a[3], box_b[3])
    y_bot = max(box_a[1], box_b[1])
    if y_bot <= y_top + 4.0:
        return False

    for tbox in table_bboxes:
        if len(tbox) == 4 and tbox[1] >= y_top - 4.0 and tbox[3] <= y_bot + 4.0:
            return True
    for pbox in prose_blocks:
        if pbox[1] >= y_top - 2.0 and pbox[3] <= y_bot + 2.0:
            return True
    return False


def _cluster_primitives(
    primitives: List[_VisualPrimitive],
    table_bboxes: List[List[float]],
    prose_blocks: List[List[float]],
    page_h: float = 792.0,
) -> List[_FigureCluster]:
    """Group nearby diagram primitives into logical complete figure regions."""
    n = len(primitives)
    if n == 0:
        return []

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    header_cutoff = page_h * 0.125
    footer_cutoff = page_h * 0.89

    for i in range(n):
        pi = primitives[i]
        pi_in_header = pi.bbox[3] <= header_cutoff
        pi_in_footer = pi.bbox[1] >= footer_cutoff
        for j in range(i + 1, n):
            pj = primitives[j]
            pj_in_header = pj.bbox[3] <= header_cutoff
            pj_in_footer = pj.bbox[1] >= footer_cutoff
            # Never weld header/footer logos into body figures
            if pi_in_header != pj_in_header or pi_in_footer != pj_in_footer:
                continue
            if (
                pi.anchor_idx is not None
                and pj.anchor_idx is not None
                and pi.anchor_idx != pj.anchor_idx
            ):
                continue
            same_anchor = pi.anchor_idx is not None and pi.anchor_idx == pj.anchor_idx
            gx, gy = (75.0, 65.0) if same_anchor else (30.0, 24.0)
            if not _boxes_overlap_or_near(pi.bbox, pj.bbox, gap_x=gx, gap_y=gy):
                continue
            if _prose_or_table_separates(pi.bbox, pj.bbox, table_bboxes, prose_blocks):
                continue
            union(i, j)

    grouped: dict[int, List[_VisualPrimitive]] = {}
    for i, prim in enumerate(primitives):
        root = find(i)
        grouped.setdefault(root, []).append(prim)

    clusters: List[_FigureCluster] = []
    for members in grouped.values():
        x0 = min(m.bbox[0] for m in members)
        y0 = min(m.bbox[1] for m in members)
        x1 = max(m.bbox[2] for m in members)
        y1 = max(m.bbox[3] for m in members)
        anchor_votes = [m.anchor_idx for m in members if m.anchor_idx is not None]
        chosen_anchor = max(set(anchor_votes), key=anchor_votes.count) if anchor_votes else None
        clusters.append(
            _FigureCluster(
                primitives=members,
                bbox=[round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                anchor_idx=chosen_anchor,
            )
        )

    clusters.sort(key=lambda c: (c.bbox[1], c.bbox[0]))
    return clusters


def _extract_diagram_component_labels(
    clip_box: List[float],
    text_blocks: List[Tuple[List[float], str]],
    anchors: List[_CaptionAnchor],
    table_bboxes: List[List[float]],
    prose_blocks: Optional[List[List[float]]] = None,
    header_blocks: Optional[List[List[float]]] = None,
    page_h: float = 792.0,
) -> Tuple[List[float], List[str]]:
    """Expand clip bounds strictly within diagram margins (never headers, footers, or below prose)."""
    cx0, cy0, cx1, cy1 = clip_box
    anchor_texts = {anc.full_text for anc in anchors}
    safe_prose = prose_blocks or []
    safe_headers = header_blocks or []

    # Compute strict vertical clamp boundaries from running headers, footers, prose, and other captions
    header_floor = max(
        [hb[3] + 2.0 for hb in safe_headers if hb[3] <= cy0 + 4.0 and hb[3] <= page_h * 0.16]
        or [page_h * 0.115 if cy0 >= page_h * 0.105 else 0.0]
    )
    footer_ceil_candidates = [
        hb[1] - 2.0 for hb in safe_headers if hb[1] >= cy1 - 4.0 and hb[1] >= page_h * 0.84
    ]
    for pb in safe_prose:
        if pb[1] >= cy1 - 4.0:
            footer_ceil_candidates.append(pb[1] - 2.0)
    for anc in anchors:
        if anc.bbox[1] >= cy1 - 2.0:
            footer_ceil_candidates.append(anc.bbox[1] - 2.0)
    lower_ceiling = min(footer_ceil_candidates) if footer_ceil_candidates else page_h * 0.86

    expanded_x0, expanded_y0, expanded_x1, expanded_y1 = cx0, cy0, cx1, cy1
    labels: List[str] = []
    seen_lower: Set[str] = set()

    footnote_or_footer_re = re.compile(
        r"^\s*(?:\d{1,2}\s+[A-Z]|Source\s*:|Note\s*:|Page\s+\d+\b|CCAC\s+OGMP\b)",
        re.IGNORECASE,
    )

    for b_box, raw_txt in text_blocks:
        txt = _norm_ws(raw_txt)
        if not txt or txt in anchor_texts or _FIGURE_CAPTION_RE.match(txt):
            continue
        if _rect_inside_any(b_box, table_bboxes, pad=2.0):
            continue
        if _rect_inside_any(b_box, safe_headers, pad=2.0) or _rect_inside_any(b_box, safe_prose, pad=2.0):
            continue
        if b_box[3] <= page_h * 0.12 or b_box[1] >= page_h * 0.855:
            continue
        if footnote_or_footer_re.match(txt):
            continue

        # Short component/flow labels inside or directly touching the diagram edges
        in_or_touching = _boxes_overlap_or_near(b_box, clip_box, gap_x=12.0, gap_y=5.0)
        if not in_or_touching:
            continue
        if len(txt) > 85 or len(txt.split()) > 12:
            continue
        # Reject full explanatory prose sentences sitting just outside the diagram box
        is_outside = b_box[1] >= cy1 - 2.0 or b_box[3] <= cy0 + 2.0
        if is_outside and txt.endswith(".") and len(txt.split()) >= 7:
            continue
        if b_box[1] < header_floor or b_box[3] > lower_ceiling:
            continue

        expanded_x0 = min(expanded_x0, b_box[0])
        expanded_y0 = max(header_floor, min(expanded_y0, b_box[1]))
        expanded_x1 = max(expanded_x1, b_box[2])
        expanded_y1 = min(lower_ceiling, max(expanded_y1, b_box[3]))

        for part in re.split(r"[\n;|]+", raw_txt):
            clean_part = _norm_ws(part)
            if (
                2 <= len(clean_part) <= 75
                and re.search(r"[A-Za-z]", clean_part)
                and clean_part.lower() not in seen_lower
            ):
                seen_lower.add(clean_part.lower())
                labels.append(clean_part)

    return [expanded_x0, expanded_y0, expanded_x1, expanded_y1], labels[:30]


def extract_page_images(
    doc: pymupdf.Document,
    page: pymupdf.Page,
    document_id: str,
    document_name: str,
    page_number: int,
    images_dir: Path,
    start_index: int = 1,
    table_bboxes: Optional[List[List[float]]] = None,
) -> Tuple[List[ImageItem], List[str]]:
    """Extract embedded images and complete vector/composite diagrams from a PDF page."""
    items: List[ImageItem] = []
    errors: List[str] = []
    next_idx = start_index
    images_dir.mkdir(parents=True, exist_ok=True)

    page_rect = page.rect
    page_w = float(page_rect.width)
    page_h = float(page_rect.height)
    safe_table_bboxes = table_bboxes or []

    # 1. Inspect text blocks for caption anchors and prose separators
    text_blocks: List[Tuple[List[float], str]] = []
    anchors: List[_CaptionAnchor] = []
    prose_blocks: List[List[float]] = []

    # Include top-of-page running header/footer text blocks so page headers separate header logos from diagrams
    header_blocks: List[List[float]] = []

    for blk in page.get_text("blocks"):
        if len(blk) < 7 or int(blk[6]) != 0:
            continue
        b_box = [round(float(blk[0]), 2), round(float(blk[1]), 2), round(float(blk[2]), 2), round(float(blk[3]), 2)]
        raw_txt = str(blk[4] or "")
        norm_txt = _norm_ws(raw_txt)
        if not norm_txt:
            continue
        text_blocks.append((b_box, raw_txt))

        m = _FIGURE_CAPTION_RE.match(norm_txt)
        if m and b_box[1] >= page_h * 0.08 and b_box[3] <= page_h * 0.90:
            anchors.append(_CaptionAnchor(label=_norm_ws(m.group(1)), full_text=norm_txt, bbox=b_box))
        elif b_box[3] <= page_h * 0.135 or b_box[1] >= page_h * 0.855:
            header_blocks.append(b_box)
        elif (
            not _rect_inside_any(b_box, safe_table_bboxes, pad=4.0)
            and (
                len(norm_txt) >= 110
                or len(norm_txt.split()) >= 18
                or (re.match(r"^\s*\d{1,2}\s+[A-Z]", norm_txt) and b_box[1] >= page_h * 0.72)
            )
        ):
            prose_blocks.append(b_box)

    primitives: List[_VisualPrimitive] = []
    seen_xrefs: Set[int] = set()

    # 2. Collect embedded raster image primitives (compositing any SMask alpha onto white)
    for img_info in page.get_images(full=True):
        xref = int(img_info[0])
        smask_xref = int(img_info[1]) if len(img_info) > 1 else 0
        if xref in seen_xrefs:
            continue
        seen_xrefs.add(xref)
        try:
            resolved = _extract_raster_bytes_with_smask(doc, xref, smask_xref)
            if not resolved:
                continue
            image_bytes, orig_ext, width, height = resolved
            if width < MIN_IMAGE_DIMENSION_PX or height < MIN_IMAGE_DIMENSION_PX:
                continue

            rects = page.get_image_rects(xref)
            if rects:
                for r in rects:
                    r_box = [round(float(r.x0), 2), round(float(r.y0), 2), round(float(r.x1), 2), round(float(r.y1), 2)]
                    # Skip embedded logos/icons sitting completely inside running header or footer strips
                    if r_box[3] <= page_h * 0.14 or r_box[1] >= page_h * 0.86:
                        continue
                    primitives.append(
                        _VisualPrimitive(
                            bbox=r_box,
                            kind="raster",
                            anchor_idx=_assign_caption_anchor(r_box, anchors),
                            xref=xref,
                            image_bytes=image_bytes,
                            width=width,
                            height=height,
                            orig_ext=orig_ext,
                        )
                    )
            else:
                primitives.append(
                    _VisualPrimitive(
                        bbox=[0.0, 0.0, float(width), float(height)],
                        kind="raster",
                        anchor_idx=None,
                        xref=xref,
                        image_bytes=image_bytes,
                        width=width,
                        height=height,
                        orig_ext=orig_ext,
                    )
                )
        except Exception as exc:
            msg = f"Failed reading image xref={xref} on '{document_name}' page {page_number}: {exc}"
            logger.error(msg)
            errors.append(msg)

    # 3. Collect vector drawing primitives (excluding table borders & page-frame/header rules)
    try:
        for drawing in page.get_drawings():
            d_rect = drawing.get("rect")
            if d_rect is None:
                continue
            x0, y0, x1, y1 = float(d_rect.x0), float(d_rect.y0), float(d_rect.x1), float(d_rect.y1)
            w, h = x1 - x0, y1 - y0
            if max(w, h) < 2.0:
                continue
            if w > page_w * 0.88 and h > page_h * 0.88:
                continue
            d_box = [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]
            if _rect_inside_any(d_box, safe_table_bboxes, pad=4.0):
                continue
            if (y1 <= page_h * 0.135 or y0 >= page_h * 0.855) and (
                (h <= 8.0 or w <= 8.0) or _assign_caption_anchor(d_box, anchors) is None
            ):
                continue
            # Ignore thin horizontal link/footnote underline rules overlapping prose blocks
            if h <= 2.2 and w >= 12.0 and any(
                _boxes_overlap_or_near(d_box, pb, gap_x=4.0, gap_y=6.0) for pb in prose_blocks
            ):
                continue
            primitives.append(
                _VisualPrimitive(
                    bbox=d_box,
                    kind="vector",
                    anchor_idx=_assign_caption_anchor(d_box, anchors),
                )
            )
    except Exception as exc:
        logger.debug("Vector drawing inspection skipped on page %d: %s", page_number, exc)

    # 4. Cluster primitives into logical figure regions
    clusters = _cluster_primitives(
        primitives,
        safe_table_bboxes,
        prose_blocks + header_blocks,
        page_h=page_h,
    )
    accepted_bboxes: List[List[float]] = []

    for cluster in clusters:
        rasters = [p for p in cluster.primitives if p.kind == "raster"]
        vectors = [p for p in cluster.primitives if p.kind == "vector"]
        has_vectors = len(vectors) >= 2
        is_composite = has_vectors or len(rasters) >= 2

        if is_composite:
            w_pt = cluster.bbox[2] - cluster.bbox[0]
            h_pt = cluster.bbox[3] - cluster.bbox[1]
            # Ignore small vector rules/lines (unless anchored directly by an explicit Figure/Exhibit label)
            if (
                cluster.anchor_idx is None
                and (w_pt < MIN_COMPOSITE_DIAGRAM_PT[0] or h_pt < MIN_COMPOSITE_DIAGRAM_PT[1])
            ) or w_pt < 28.0 or h_pt < 22.0:
                continue

            expanded_box, comp_labels = _extract_diagram_component_labels(
                cluster.bbox,
                text_blocks=text_blocks,
                anchors=anchors,
                table_bboxes=safe_table_bboxes,
                prose_blocks=prose_blocks,
                header_blocks=header_blocks,
                page_h=page_h,
            )
            # Require either an anchor label, multiple rasters, or meaningful drawing density
            if cluster.anchor_idx is None and not comp_labels and len(rasters) == 0 and len(vectors) < 4:
                continue

            # Clamp padding strictly clear of header logos, footnotes/footers, and paragraphs below
            pad = 4.0
            clip_x0 = max(0.0, expanded_box[0] - pad)
            clip_y0 = max(0.0, expanded_box[1] - pad)
            clip_x1 = min(page_w, expanded_box[2] + pad)
            clip_y1 = min(page_h, expanded_box[3] + pad)

            for hb in header_blocks:
                if hb[3] <= expanded_box[1] + 4.0 and hb[3] <= page_h * 0.16:
                    clip_y0 = max(clip_y0, hb[3] + 2.0)
                if hb[1] >= expanded_box[3] - 4.0 and hb[1] >= page_h * 0.84:
                    clip_y1 = min(clip_y1, hb[1] - 2.0)
            for pb in prose_blocks:
                if pb[1] >= expanded_box[3] - 4.0:
                    clip_y1 = min(clip_y1, pb[1] - 2.0)
                elif pb[3] <= expanded_box[1] + 4.0:
                    clip_y0 = max(clip_y0, pb[3] + 2.0)

            if clip_y1 <= clip_y0 + 20.0 or clip_x1 <= clip_x0 + 20.0:
                continue

            clip_rect = pymupdf.Rect(clip_x0, clip_y0, clip_x1, clip_y1)
            final_box = [
                round(float(clip_rect.x0), 2),
                round(float(clip_rect.y0), 2),
                round(float(clip_rect.x1), 2),
                round(float(clip_rect.y1), 2),
            ]
            if any(_bbox_iou(final_box, prev) >= 0.82 for prev in accepted_bboxes):
                continue

            pix = page.get_pixmap(clip=clip_rect, dpi=200)
            if pix.width < MIN_STANDALONE_RASTER_PX or pix.height < MIN_STANDALONE_RASTER_PX:
                continue
            with Image.frombytes("RGB", (pix.width, pix.height), pix.samples) as comp_pil:
                if _is_low_variance_tiny_artifact(comp_pil):
                    continue

            file_name = f"page_{page_number:03d}_img_{next_idx:04d}.png"
            target_path = images_dir / file_name
            pix.save(str(target_path))

            accepted_bboxes.append(final_box)
            image_id = f"image_{next_idx:04d}"
            items.append(
                ImageItem(
                    content_id=image_id,
                    document=document_name,
                    page=page_number,
                    image_id=image_id,
                    image_path=f"images/{document_id}/{file_name}",
                    image_url=f"/api/documents/{document_id}/images/{file_name}",
                    file_name=file_name,
                    width=int(pix.width),
                    height=int(pix.height),
                    format="png",
                    bbox=final_box,
                    ocr_text=None,
                    component_labels=comp_labels,
                    is_composite_diagram=True,
                )
            )
            next_idx += 1
        elif len(rasters) == 1:
            prim = rasters[0]
            if not prim.image_bytes:
                continue
            if any(_bbox_iou(prim.bbox, prev) >= 0.85 for prev in accepted_bboxes):
                continue
            try:
                with Image.open(io.BytesIO(prim.image_bytes)) as pil_img:
                    if _is_low_variance_tiny_artifact(pil_img):
                        continue
                    target_ext = "jpeg" if prim.orig_ext in ("jpg", "jpeg") else "png"
                    file_name = f"page_{page_number:03d}_img_{next_idx:04d}.{target_ext}"
                    target_path = images_dir / file_name
                    if target_ext == "jpeg":
                        rgb_img = pil_img.convert("RGB") if pil_img.mode not in ("RGB", "L") else pil_img
                        rgb_img.save(target_path, format="JPEG", quality=92)
                    else:
                        out_img = pil_img.convert("RGBA") if pil_img.mode in ("CMYK", "P", "LA") else pil_img
                        out_img.save(target_path, format="PNG")

                accepted_bboxes.append(prim.bbox)
                image_id = f"image_{next_idx:04d}"
                items.append(
                    ImageItem(
                        content_id=image_id,
                        document=document_name,
                        page=page_number,
                        image_id=image_id,
                        image_path=f"images/{document_id}/{file_name}",
                        image_url=f"/api/documents/{document_id}/images/{file_name}",
                        file_name=file_name,
                        width=prim.width,
                        height=prim.height,
                        format=target_ext,
                        bbox=prim.bbox,
                        ocr_text=None,
                        component_labels=[],
                        is_composite_diagram=False,
                    )
                )
                next_idx += 1
            except Exception as exc:
                msg = f"Failed saving standalone image xref={prim.xref} on page {page_number}: {exc}"
                logger.error(msg)
                errors.append(msg)

    return items, errors
