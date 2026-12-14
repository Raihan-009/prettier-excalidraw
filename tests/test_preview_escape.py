"""Tests for the SVG escaping of values that come from a .excalidraw file (#81).

A diagram file can be written by anyone, so nothing from it may reach the
rendered SVG as markup: colours, strokeWidth, geometry and dataURLs are
escaped or coerced before they enter an attribute.

Run:  python3 -m unittest discover -s tests -v
"""
import os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "prettier-excalidraw", "scripts")
sys.path.insert(0, SCRIPTS)

import preview  # noqa: E402


def doc(**extra):
    return {
        "type": "excalidraw",
        "elements": [dict({
            "id": "r1", "type": "rectangle", "x": 0, "y": 0, "width": 100, "height": 50,
            "strokeColor": "#1e1e1e", "backgroundColor": "#a5d8ff",
            "strokeWidth": 2, "opacity": 100,
        }, **extra)],
        "files": {},
    }


class TestEscape(unittest.TestCase):
    def rendered(self, d, groups=True):
        return preview.render_svg(d, groups=groups)

    def test_colour_breakout_is_escaped(self):
        evil = '#1e1e1e"><script>alert(1)</script><rect x="0'
        svg = self.rendered(doc(strokeColor=evil))
        self.assertNotIn("<script>", svg)
        self.assertIn("&lt;script&gt;", svg)  # shown as text, never parsed as markup

    def test_background_colour_handler_is_escaped(self):
        svg = self.rendered(doc(backgroundColor='#a5d8ff" onmouseover="alert(2)'))
        self.assertNotIn('" onmouseover="', svg)
        self.assertIn("onmouseover=&quot;", svg)

    def test_image_dataurl_breakout_is_escaped(self):
        d = doc()
        d["elements"].append({"id": "i1", "type": "image", "x": 5, "y": 5, "width": 30,
                              "height": 30, "fileId": "f1"})
        d["files"] = {"f1": {"mimeType": "image/svg+xml",
                             "dataURL": 'data:image/svg+xml;base64,SGVsbG8=" onerror="alert(3)" x="'}}
        svg = self.rendered(d)
        self.assertNotIn('" onerror="', svg)
        self.assertIn("onerror=&quot;", svg)

    def test_string_geometry_does_not_crash(self):
        svg = self.rendered(doc(x='0"><script>alert(9)</script>', y="1", width="100", height="50"))
        self.assertNotIn("<script>", svg)
        self.assertIn('x="0"', svg)  # hostile geometry reads as 0, renders at the origin

    def test_bad_points_do_not_crash(self):
        # points are only read on arrows/lines/freedraw, so the test puts them there
        d = doc()
        d["elements"].append({"id": "a1", "type": "arrow", "x": 0, "y": 0, "width": 10,
                              "height": 10, "points": [["a", "b"], "nope", [1, 2, 3]]})
        svg = self.rendered(d)
        self.assertTrue(svg.startswith("<svg"))  # malformed points fall back, no exception
        self.assertIn("<polyline", svg)  # the arrow still draws: a bad point falls back
        self.assertIn("1,2", svg)  # and a three-item point keeps its first two items

    def test_benign_diagram_unchanged(self):
        svg = self.rendered(doc())
        self.assertIn('fill="#a5d8ff" stroke="#1e1e1e"', svg)
        self.assertIn('width="100"', svg)


    def test_element_type_breakout_is_escaped_in_the_html_export(self):
        import export  # the grouped path export.py --html wraps
        d = doc()
        d["elements"].append({"id": "e1", "type": 'region"><script>alert(1)</script>',
                              "x": 1, "y": 1, "width": 5, "height": 5})
        page = export.to_html(self.rendered(d, groups=True), title="t")
        self.assertNotIn("<script>alert(1)", page)  # the payload never parses as markup
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)  # it is text in the class


if __name__ == "__main__":
    unittest.main()
