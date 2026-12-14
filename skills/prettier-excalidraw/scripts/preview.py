#!/usr/bin/env python3
"""Render a rough SVG preview of a .excalidraw file so layout can be checked
without opening Excalidraw. Boxes, text, images and arrows only; good enough
to spot overlaps, misplaced labels and arrow routing.

Usage:
    python3 preview.py diagram.excalidraw out.svg [--square]
--square pads the canvas to a square so a quick-look thumbnail does not crop a
wide diagram. On macOS, rasterise with:
    qlmanage -t -s 2400 -o <dir> out.svg        -> <dir>/out.svg.png
Standard library only.
"""
import html, json, sys
from exstyle import bbox

FONT_CSS = {8: "'Comic Shanns', 'Comic Mono', monospace", 6: "'Nunito', sans-serif"}


def _attr(value):
    """Escape a value that goes into an SVG attribute, so a diagram file can
    never break out of one with a hand-edited colour or dataURL (#81)."""
    return html.escape(str(value), quote=True)


def _num(value, default=0.0):
    """A number from a document field. A value that is already an int or a
    float is kept as it is, so the output of benign diagrams is unchanged;
    anything else is read as a float, and a diagram file that writes a string
    where a number belongs reads as the default instead of raising or reaching
    the SVG markup (#81)."""
    if isinstance(value, (int, float)):
        return value
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_doc(els, files):
    """A copy of the document with geometry as floats and colours/dataURLs
    escaped, so nothing from the file reaches the SVG raw (#81)."""
    out = []
    for e in els:
        e = dict(e)
        for k, d in (("x", 0), ("y", 0), ("width", 0), ("height", 0), ("opacity", 100),
                     ("fontSize", 20), ("lineHeight", 1.25), ("strokeWidth", 2)):
            if k in e:
                e[k] = _num(e[k], d)
        for k in ("strokeColor", "backgroundColor"):
            if k in e:
                e[k] = _attr(e[k])
        pts = e.get("points")
        if pts:
            e["points"] = [[_num(p[0]), _num(p[1])] for p in pts
                           if isinstance(p, (list, tuple)) and len(p) >= 2] or [[0, 0]]
        out.append(e)
    files = files if isinstance(files, dict) else {}
    files = {k: {**v, "dataURL": _attr(v["dataURL"])} for k, v in files.items() if v.get("dataURL")}
    return out, files


def render_svg(d, square=False, fonts=None, groups=False):
    """Return the SVG text for an Excalidraw document.
    fonts: {family-name: [woff2 bytes, ...]} to embed as @font-face (see export.py).
    groups: wrap each element in <g id=... class=... data-...> so a page can style and
    script it (see export.py --html); the drawing itself is identical either way."""
    els = [e for e in d["elements"] if not e.get("isDeleted")]
    els, files = _safe_doc(els, d.get("files", {}))
    byid = {e["id"]: e for e in els}
    xs0, ys0, xs1, ys1 = zip(*(bbox(e) for e in els))
    pad = 40
    minx, miny, maxx, maxy = min(xs0) - pad, min(ys0) - pad, max(xs1) + pad, max(ys1) + pad
    if square:
        w, h = maxx - minx, maxy - miny
        if w > h:
            miny -= (w - h) / 2; maxy += (w - h) / 2
        else:
            minx -= (h - w) / 2; maxx += (h - w) / 2
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
             f'viewBox="{minx} {miny} {maxx-minx} {maxy-miny}" width="{maxx-minx}" height="{maxy-miny}">',
             f'<rect x="{minx}" y="{miny}" width="{maxx-minx}" height="{maxy-miny}" fill="#fff"/>']
    for e in els:
        if groups:
            parts.append(_group_open(e, byid))
        t = e["type"]; op = e.get("opacity", 100) / 100
        sc = e.get("strokeColor", "#1e1e1e"); sw = e.get("strokeWidth", 2)
        dash = {"dotted": f'stroke-dasharray="{sw*1.5} {sw*3}"', "dashed": f'stroke-dasharray="{sw*4} {sw*3}"'}.get(e.get("strokeStyle"), "")
        if t in ("rectangle", "ellipse", "diamond"):
            fill = e.get("backgroundColor", "transparent")
            fill = "none" if fill == "transparent" else fill
            if t == "rectangle":
                parts.append(f'<rect x="{e["x"]}" y="{e["y"]}" width="{e["width"]}" height="{e["height"]}" fill="{fill}" stroke="{sc}" stroke-width="{sw}" opacity="{op}" {dash}/>')
            elif t == "ellipse":
                parts.append(f'<ellipse cx="{e["x"]+e["width"]/2}" cy="{e["y"]+e["height"]/2}" rx="{e["width"]/2}" ry="{e["height"]/2}" fill="{fill}" stroke="{sc}" stroke-width="{sw}" opacity="{op}"/>')
            else:
                x, y, w, h = e["x"], e["y"], e["width"], e["height"]
                parts.append(f'<polygon points="{x+w/2},{y} {x+w},{y+h/2} {x+w/2},{y+h} {x},{y+h/2}" fill="{fill}" stroke="{sc}" stroke-width="{sw}" opacity="{op}"/>')
        elif t == "text":
            fs = e.get("fontSize", 20); ff = FONT_CSS.get(e.get("fontFamily"), "monospace")
            lines = e["text"].split("\n"); lh = fs * e.get("lineHeight", 1.25)
            anchor = {"center": "middle", "right": "end"}.get(e.get("textAlign"), "start")
            ax = {"middle": e["x"] + e["width"] / 2, "end": e["x"] + e["width"]}.get(anchor, e["x"])
            longest = max(len(l) for l in lines) or 1
            for i, line in enumerate(lines):
                # force each line to the width Excalidraw stored, so the preview shows the real layout
                tl = e["width"] * len(line) / longest
                parts.append(f'<text xml:space="preserve" x="{ax}" y="{e["y"] + lh*i + fs*0.95}" font-size="{fs}" font-family="{ff}" fill="{sc}" text-anchor="{anchor}" opacity="{op}" textLength="{tl:.1f}" lengthAdjust="spacingAndGlyphs">{html.escape(line)}</text>')
        elif t == "image":
            f = files.get(e.get("fileId"))
            if f:
                parts.append(f'<image x="{e["x"]}" y="{e["y"]}" width="{e["width"]}" height="{e["height"]}" xlink:href="{f["dataURL"]}" preserveAspectRatio="none"/>')
            else:
                parts.append(f'<rect x="{e["x"]}" y="{e["y"]}" width="{e["width"]}" height="{e["height"]}" fill="#eee" stroke="#999"/>')
        elif t in ("arrow", "line", "freedraw"):
            pts = [(e["x"] + p[0], e["y"] + p[1]) for p in e.get("points", [])]
            if len(pts) < 2: continue
            fill = e.get("backgroundColor", "transparent") if t == "line" and len(pts) > 2 else "none"
            fill = "none" if fill == "transparent" else fill
            cls = ' class="line"' if groups else ""
            parts.append(f'<polyline{cls} points="{" ".join(f"{x},{y}" for x, y in pts)}" fill="{fill}" stroke="{sc}" stroke-width="{sw}" opacity="{op}" stroke-linejoin="round" {dash}/>')
            for key, idx, prev in (("endArrowhead", -1, -2), ("startArrowhead", 0, 1)):
                head = e.get(key)
                if head and t == "arrow":
                    (x1, y1), (x0, y0) = pts[idx], pts[prev]
                    import math
                    ang = math.atan2(y1 - y0, x1 - x0); L = 14 if sw <= 2 else 20
                    a1 = (x1 - L*math.cos(ang - 0.4), y1 - L*math.sin(ang - 0.4))
                    a2 = (x1 - L*math.cos(ang + 0.4), y1 - L*math.sin(ang + 0.4))
                    hf = "#fff" if "outline" in head else sc
                    if head in ("arrow",):
                        parts.append(f'<polyline points="{a1[0]},{a1[1]} {x1},{y1} {a2[0]},{a2[1]}" fill="none" stroke="{sc}" stroke-width="{sw}"/>')
                    else:
                        parts.append(f'<polygon points="{a1[0]},{a1[1]} {x1},{y1} {a2[0]},{a2[1]}" fill="{hf}" stroke="{sc}" stroke-width="{sw}"/>')
        if groups:
            parts.append("</g>")
    parts.append("</svg>")
    if fonts:
        import base64
        faces = []
        for fam, blobs in fonts.items():
            for blob in blobs:
                faces.append(f"@font-face{{font-family:'{fam}';src:url(data:font/woff2;base64,"
                             f"{base64.b64encode(blob).decode()}) format('woff2');}}")
        parts.insert(1, "<style>" + "".join(faces) + "</style>")
    return "\n".join(parts)


def _kind(e, byid):
    """What a page should treat the element as: region, box, label, text, image, arrow, line."""
    t = e["type"]
    if t == "text":
        return "label" if e.get("containerId") else "text"
    if t in ("rectangle", "ellipse", "diamond"):
        has_label = any(b.get("type") == "text" and b["id"] in byid for b in e.get("boundElements") or [])
        return "box" if has_label else "region"
    if t == "arrow":
        return "arrow"
    if t in ("line", "freedraw"):
        return "line"
    return t


def _tooltip(e, byid):
    """The hover text for a shape: spec `tooltip`, else the label's [bracketed] second line."""
    custom = e.get("customData") or {}
    if custom.get("tooltip"):
        return str(custom["tooltip"])
    for b in e.get("boundElements") or []:
        if b.get("type") == "text" and b["id"] in byid:
            lines = byid[b["id"]]["text"].split("\n")
            for line in lines[1:]:
                line = line.strip()
                if line.startswith("[") and line.endswith("]"):
                    return line[1:-1].strip()
    return ""


def _group_open(e, byid):
    kind = _kind(e, byid)
    attrs = [f'id="{html.escape(e["id"], quote=True)}"',
             f'class="{html.escape(kind, quote=True)}"']
    custom = e.get("customData") or {}
    if kind == "arrow":
        a = (e.get("startBinding") or {}).get("elementId") or ""
        b = (e.get("endBinding") or {}).get("elementId") or ""
        attrs.append(f'data-from="{html.escape(a, quote=True)}" data-to="{html.escape(b, quote=True)}"')
        if e.get("startArrowhead"):
            attrs.append('data-bidirectional="1"')
        if custom.get("flow") is False:
            attrs.append('data-flow="off"')
    elif kind == "label":
        attrs.append(f'data-for="{html.escape(e["containerId"], quote=True)}"')
    if e.get("link"):
        attrs.append(f'data-link="{html.escape(str(e["link"]), quote=True)}"')
    tip = _tooltip(e, byid) if kind in ("box", "region", "image") else ""
    title = f"<title>{html.escape(tip)}</title>" if tip else ""
    return f'<g {" ".join(attrs)}>{title}'


def main():
    if len(sys.argv) < 3:
        print(__doc__); sys.exit(2)
    src, out = sys.argv[1], sys.argv[2]
    square = "--square" in sys.argv
    d = json.load(open(src, encoding="utf-8"))
    open(out, "w", encoding="utf-8").write(render_svg(d, square=square))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
