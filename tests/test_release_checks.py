"""Offline tests for the release checker: privacy patterns, file rules and metadata-free published assets."""
import importlib.util
import io
import struct
import unittest
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_repository", ROOT / "scripts" / "check_repository.py")
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)


def png_chunk(kind: bytes, data: bytes = b"") -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def png(*extra: bytes) -> bytes:
    header = png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
    return b"\x89PNG\r\n\x1a\n" + header + b"".join(extra) + png_chunk(b"IDAT", zlib.compress(b"\x00\x00")) + png_chunk(b"IEND")


def gif(*extensions: bytes) -> bytes:
    screen = b"GIF89a" + struct.pack("<HHBBB", 1, 1, 0x80, 0, 0) + b"\x00\x00\x00\xff\xff\xff"
    frame = b"\x2c" + struct.pack("<HHHHB", 0, 0, 1, 1, 0) + b"\x02\x02\x44\x01\x00"
    return screen + b"".join(extensions) + frame + b"\x3b"


def pptx(extra=None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as package:
        package.writestr("ppt/presentation.xml", "<p:presentation/>")
        for name, text in (extra or {}).items():
            package.writestr(name, text)
    return buffer.getvalue()


class ImageAndDocumentTests(unittest.TestCase):
    def test_png_rules(self):
        check.validate_png(png())
        with self.assertRaisesRegex(ValueError, "metadata"):
            check.validate_png(png(png_chunk(b"tEXt", b"Author\x00someone")))
        broken = bytearray(png())
        broken[-1] ^= 1
        with self.assertRaisesRegex(ValueError, "checksum"):
            check.validate_png(bytes(broken))

    def test_gif_rules(self):
        loop = b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"
        check.validate_gif(gif(loop, b"\x21\xf9\x04\x00\x0a\x00\x00\x00"))
        with self.assertRaisesRegex(ValueError, "comment"):
            check.validate_gif(gif(b"\x21\xfe\x05hello\x00"))
        with self.assertRaisesRegex(ValueError, "XMP"):
            check.validate_gif(gif(b"\x21\xff\x0bXMP DataXMP\x02ab\x00"))
        with self.assertRaisesRegex(ValueError, "trailer"):
            check.validate_gif(gif() + b"extra")

    def test_pptx_rules(self):
        check.validate_pptx(pptx())
        with self.assertRaisesRegex(ValueError, "encrypted"):
            check.validate_pptx(check.OLE_SIGNATURE + b"\x00" * 64)
        with self.assertRaisesRegex(ValueError, "custom"):
            check.validate_pptx(pptx({"docProps/custom.xml": "<Properties/>"}))
        with self.assertRaisesRegex(ValueError, "label"):
            check.validate_pptx(pptx({"ppt/slides/slide1.xml": "<x MSIP_Label_test='1'/>"}))
        endpoint = "https://" + "contoso-ai" + ".services.ai.azure.com"
        with self.assertRaisesRegex(ValueError, "endpoint"):
            check.validate_pptx(pptx({"ppt/slides/slide1.xml": f"<a:t>{endpoint}</a:t>"}))

    def test_pdf_page_count(self):
        page = b"<</Type /Page /Parent 2 0 R>>"
        check.validate_pdf(b"%PDF-1.7\n" + page + b"\n%%EOF\n")
        with self.assertRaisesRegex(ValueError, "2 pages"):
            check.validate_pdf(b"%PDF-1.7\n" + page + page + b"\n%%EOF\n")

    def test_shipped_binaries_are_clean(self):
        for name in sorted(check.EXPECTED_BINARIES):
            with self.subTest(name=name):
                check.inspect_source(ROOT / name)

    def test_readme_shows_every_image(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for image in sorted((ROOT / "docs" / "images").iterdir()):
            with self.subTest(image=image.name):
                self.assertIn(f"docs/images/{image.name}", readme)


class PrivacyRuleTests(unittest.TestCase):
    def test_private_values_are_flagged(self):
        samples = [
            "https://" + "contoso-ai" + ".services.ai.azure.com",
            "https://" + "contoso" + ".openai.azure.com/",
            "someone" + "@" + "contoso.com",
            "12345678-" + "1234-1234-1234-" + "123456789abc",
            "client_secret" + " = " + "A" * 40,
        ]
        for text in samples:
            with self.subTest(text=text), self.assertRaises(ValueError):
                check.scan_text(text)

    def test_placeholders_are_allowed(self):
        for text in [
            "https://<your-foundry-resource>.services.ai.azure.com",
            "https://&lt;your-foundry-resource&gt;.services.ai.azure.com",
            "someone@example.com",
            "123+user@users.noreply.github.com",
            "00000000-0000-0000-0000-000000000000",
            "MSDECISION_API_KEY=<optional: only if you cannot use Entra ID>",
        ]:
            with self.subTest(text=text):
                check.scan_text(text)

    def test_local_files_are_blocked(self):
        for name in ["docs/server.pem", "id_ed25519", "keys/demo.pfx", ".env", ".env.local", "settings.local.json",
                     "results/20260101-000000_msdecision/summary.json", "data/your_events.csv", ".venv/lib/x.py",
                     "__pycache__/app.cpython-312.pyc"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                check.inspect_source(ROOT / name)

    def test_unreviewed_binary_is_blocked(self):
        with self.assertRaisesRegex(ValueError, "Unexpected binary"):
            check.inspect_source(ROOT / "docs" / "images" / "new-screenshot.png")


if __name__ == "__main__":
    unittest.main()
