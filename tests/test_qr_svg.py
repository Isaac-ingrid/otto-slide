import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _qr_svg as qr
import deck_shell
import html_to_pptx
import lint_deck
import verify_deck

REPO_ROOT = Path(__file__).resolve().parents[1]


class QrSvgTest(unittest.TestCase):
    def _rs_syndrome(self, codeword_poly: list[int], ec_len: int) -> list[int]:
        """Independent GF(256) syndrome evaluator: valid RS codewords yield all-zero syndromes."""
        syndromes: list[int] = []
        for i in range(ec_len):
            root = qr._GF_EXP[i]
            acc = 0
            for coeff in codeword_poly:
                acc = qr._gf_mul(acc, root) ^ coeff
            syndromes.append(acc)
        return syndromes

    def test_versions_1_to_6_matrix_dimensions_function_patterns_and_rs_syndromes(self):
        samples = [
            (1, 21, "otto-slide"),
            (2, 25, "https://otto.local/rag"),
            (3, 29, "https://github.com/Isaac-ingrid/otto-slide"),
            (4, 33, "https://github.com/Isaac-ingrid/otto-slide/releases/tag/v0.4.0"),
            (5, 37, "https://github.com/Isaac-ingrid/otto-slide/blob/main/scripts/_qr_svg.py"),
            (6, 41, "https://github.com/Isaac-ingrid/otto-slide?mode=offline&tier=0&target=pptx-surfaces-and-signatures-v040"),
        ]
        self.assertEqual(qr._format_bits_m(0), 0x5412)
        self.assertEqual(qr._format_bits_m(2), 0x5E7C)

        v1_cw = qr._encode_codewords(b"HELLO", 1)
        self.assertEqual(len(v1_cw), 26)
        self.assertEqual(v1_cw[:6], [0x40, 0x54, 0x84, 0x54, 0xC4, 0xC4])
        self.assertEqual(self._rs_syndrome(v1_cw, 10), [0] * 10)

        for expected_ver, expected_dim, text in samples:
            with self.subTest(version=expected_ver):
                raw_bytes = text.encode("utf-8")
                self.assertEqual(qr._pick_version(len(raw_bytes)), expected_ver)
                mat = qr.encode_qr_matrix(text)
                self.assertEqual(len(mat), expected_dim)
                self.assertTrue(all(len(row) == expected_dim for row in mat))

                for top, left in ((0, 0), (0, expected_dim - 7), (expected_dim - 7, 0)):
                    for r in range(7):
                        for c in range(7):
                            expect_dark = r in (0, 6) or c in (0, 6) or (2 <= r <= 4 and 2 <= c <= 4)
                            self.assertEqual(mat[top + r][left + c], int(expect_dark))
                self.assertEqual(mat[expected_dim - 8][8], 1)

                total_cw, ec_len, g1_b, g1_cw, _g2_b, _g2_cw = qr._V_PARAMS_M[expected_ver]
                interleaved = qr._encode_codewords(raw_bytes, expected_ver)
                self.assertEqual(len(interleaved), total_cw + ec_len * g1_b)
                for blk_i in range(g1_b):
                    data_blk = [interleaved[col * g1_b + blk_i] for col in range(g1_cw)]
                    ec_blk = [interleaved[total_cw + col * g1_b + blk_i] for col in range(ec_len)]
                    self.assertEqual(self._rs_syndrome(data_blk + ec_blk, ec_len), [0] * ec_len)

        with self.assertRaisesRegex(ValueError, "must not be empty"):
            qr.encode_qr_matrix("")
        with self.assertRaisesRegex(ValueError, "too long"):
            qr.encode_qr_matrix("x" * 107)

    def test_single_compound_path_attribute_passthrough_fragment_lint_and_pptx_export(self):
        expanded = qr.expand_data_qrs(
            '<svg id="closing-qr" data-qr="https://github.com/Isaac-ingrid/otto-slide" '
            'data-lightbox="true" data-morph-id="qr-hero" data-anim-trigger="click" data-anim-order="2"></svg>'
        )
        root_el = ET.fromstring(expanded)
        self.assertEqual(root_el.attrib.get("id"), "closing-qr")
        self.assertEqual(root_el.attrib.get("data-lightbox"), "true")
        self.assertEqual(root_el.attrib.get("data-morph-id"), "qr-hero")
        self.assertEqual(root_el.attrib.get("data-anim-trigger"), "click")
        self.assertEqual(root_el.attrib.get("data-anim-order"), "2")
        self.assertEqual(root_el.attrib.get("role"), "img")
        self.assertEqual(len([el for el in root_el if el.tag.endswith("rect")]), 1)
        self.assertEqual(len([el for el in root_el if el.tag.endswith("path")]), 1)

        # Standalone raw fragment containing <svg data-qr="..."> passes lint_deck.py --strict-svg directly
        s08_frag = REPO_ROOT / "assets" / "visual-styles" / "layouts" / "s08-terminal-qr-closing.html"
        frag_lint = lint_deck.lint_deck_file(s08_frag, offline=True, strict_svg=True, check_contrast=False)
        self.assertEqual(frag_lint["status"], "OK", frag_lint["errors"])
        self.assertNotIn("--input ", s08_frag.read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad_frag = root / "bad-qr.html"
            bad_frag.write_text('<svg data-qr=""></svg>', encoding="utf-8")
            bad_lint = lint_deck.lint_deck_file(bad_frag, offline=True, strict_svg=True, check_contrast=False)
            self.assertEqual(bad_lint["status"], "FAIL")
            self.assertTrue(any("data-qr" in err for err in bad_lint["errors"]))

            html_out = root / "index.html"
            pptx_out = root / "qr.pptx"
            deck_shell.compose_deck_file(
                [{
                    "html": (
                        "<h1>Offline QR Verification</h1>"
                        '<svg id="hero-qr" data-qr="https://github.com/Isaac-ingrid/otto-slide" '
                        'style="position:absolute;left:1400px;top:360px;width:280px;height:280px"></svg>'
                    ),
                }],
                html_out,
                theme={"skin": "corporate"},
            )
            lint_rep = lint_deck.lint_deck_file(html_out, offline=True, strict_svg=True)
            self.assertEqual(lint_rep["status"], "OK", lint_rep["errors"])
            self.assertEqual(lint_rep["warnings"], [])

            # Verify --input compatibility alias on html_to_pptx CLI alongside 2-shape vector compilation
            rc = html_to_pptx.main(["--input", str(html_out), "--out", str(pptx_out), "--no-browser", "--audit"])
            self.assertEqual(rc, 0)
            comp = html_to_pptx.compile_html_to_pptx(html_out, pptx_out, no_browser=True, do_audit=True)
            self.assertTrue(comp["ok"], comp.get("audit"))
            self.assertEqual(comp["compiled_slides"][0]["vector_shapes"], 2)
            v_rep = verify_deck.verify_deliverables(html_out, pptx_path=pptx_out, skip_render=True)
            self.assertTrue(v_rep["verification_ok"], v_rep["issues"])


if __name__ == "__main__":
    unittest.main()
