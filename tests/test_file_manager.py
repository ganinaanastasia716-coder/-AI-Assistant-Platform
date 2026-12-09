import io
import json
import subprocess
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches
from PIL import Image

from file_storage import (
    FileAccessError,
    FileManager,
    FileNotFoundError,
    FileValidationError,
)


class FakeKnowledgeBase:
    def __init__(self):
        self.records = {}
        self.next_id = 1

    def add_knowledge(self, agent_name, title, content, category, metadata):
        record_id = self.next_id
        self.next_id += 1
        self.records[record_id] = {
            "id": record_id,
            "agent_name": agent_name,
            "title": title,
            "content": content,
            "category": category,
            "metadata": metadata,
        }
        return record_id

    def update_knowledge(self, record_id, content):
        if record_id not in self.records:
            return False
        self.records[record_id]["content"] = content
        return True

    def delete_knowledge(self, record_id):
        return self.records.pop(record_id, None) is not None

    def search_knowledge(
        self,
        agent_name,
        query,
        metadata_filters=None,
        n_results=20,
    ):
        query = query.casefold()
        matches = []
        for record in self.records.values():
            if record["agent_name"] != agent_name:
                continue
            if metadata_filters and any(
                record["metadata"].get(key) != value
                for key, value in metadata_filters.items()
            ):
                continue
            if query not in (
                record["title"] + " " + record["content"]
            ).casefold():
                continue
            matches.append(record)
        return matches[:n_results]


class FakeMemory:
    def __init__(self):
        self.facts = []

    def add_fact(self, user_id, key, value):
        self.facts.append((user_id, key, value))


class FakeAIService:
    def __init__(self, response="File analysis complete."):
        self.response = response
        self.media_seen = []

    @contextmanager
    def with_media(self, media_parts):
        self.media_seen.append(media_parts)
        yield

    def generate_text(self, prompt, system_instruction=None):
        self.prompt = prompt
        return self.response


def create_text_pdf(text):
    content_stream = f"BT /F1 12 Tf 72 220 Td ({text}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        (
            f"<< /Length {len(content_stream)} >>\nstream\n".encode("ascii")
            + content_stream
            + b"\nendstream"
        ),
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, value in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode("ascii"))
        output.extend(value)
        output.extend(b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(output)


class FileManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.knowledge = FakeKnowledgeBase()
        self.memory = FakeMemory()
        self.manager = FileManager(
            database_path=str(self.root / "files.sqlite3"),
            storage_root=str(self.root / "storage"),
            knowledge_base=self.knowledge,
            memory=self.memory,
            max_file_size=5 * 1024 * 1024,
            max_total_storage=20 * 1024 * 1024,
        )

    def tearDown(self):
        self.manager.close()
        self.temp_dir.cleanup()

    def upload(self, filename, content, **options):
        return self.manager.save_upload(
            "user-a",
            filename,
            io.BytesIO(content),
            **options,
        )

    def test_chat_file_is_scoped_to_user_and_chat(self):
        record = self.upload(
            "../private-notes.txt",
            b"Only for the current conversation.",
            purpose="chat",
            chat_id="chat-a",
        )
        self.assertEqual(record["display_name"], "private-notes.txt")
        self.assertEqual(
            self.manager.extract_text("user-a", record["id"]),
            "Only for the current conversation.",
        )
        prepared = self.manager.prepare_for_chat(
            "user-a",
            [record["id"]],
            "chat-a",
        )
        self.assertIn("Only for the current conversation.", prepared["text_context"])
        self.assertFalse(self.memory.facts)
        with self.assertRaises(FileAccessError):
            self.manager.prepare_for_chat(
                "user-a",
                [record["id"]],
                "another-chat",
            )
        with self.assertRaises(FileNotFoundError):
            self.manager.get_file("user-b", record["id"])
        self.assertEqual(
            Path(record["path"]).parent.resolve(),
            self.manager.storage_root.resolve(),
        )

    def test_supported_documents_extract_text(self):
        document = Document()
        document.add_paragraph("DOCX extract marker")
        docx_content = io.BytesIO()
        document.save(docx_content)

        workbook = Workbook()
        workbook.active.append(["Quarter", "Q1"])
        workbook.active.append(["Revenue", 120])
        xlsx_content = io.BytesIO()
        workbook.save(xlsx_content)

        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        textbox = slide.shapes.add_textbox(
            Inches(1),
            Inches(1),
            Inches(4),
            Inches(1),
        )
        textbox.text = "PPTX extract marker"
        pptx_content = io.BytesIO()
        presentation.save(pptx_content)

        samples = [
            ("report.pdf", create_text_pdf("PDF extract marker"), "PDF extract marker"),
            ("report.docx", docx_content.getvalue(), "DOCX extract marker"),
            ("report.xlsx", xlsx_content.getvalue(), "Revenue | 120"),
            ("report.pptx", pptx_content.getvalue(), "PPTX extract marker"),
            ("table.csv", b"Name,Value\nItem,42\n", "Item | 42"),
        ]
        for filename, content, expected in samples:
            with self.subTest(filename=filename):
                record = self.upload(filename, content, purpose="library")
                extracted = self.manager.extract_text("user-a", record["id"])
                self.assertIn(expected, extracted)

    def test_image_preview_and_video_frame_audio_extraction(self):
        image_buffer = io.BytesIO()
        Image.new("RGB", (48, 48), color="blue").save(image_buffer, format="PNG")
        image_record = self.upload(
            "photo.png",
            image_buffer.getvalue(),
            purpose="library",
        )
        image_parts = self.manager.media_parts("user-a", image_record["id"])
        self.assertEqual(len(image_parts), 1)
        self.assertEqual(image_parts[0]["mime_type"], "image/jpeg")

        document = Document()
        document.add_picture(io.BytesIO(image_buffer.getvalue()))
        docx_content = io.BytesIO()
        document.save(docx_content)
        document_record = self.upload(
            "photo.docx",
            docx_content.getvalue(),
            purpose="library",
        )
        self.assertEqual(
            self.manager.media_parts("user-a", document_record["id"])[0]["mime_type"],
            "image/jpeg",
        )

        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        slide.shapes.add_picture(
            io.BytesIO(image_buffer.getvalue()),
            Inches(1),
            Inches(1),
        )
        pptx_content = io.BytesIO()
        presentation.save(pptx_content)
        presentation_record = self.upload(
            "photo.pptx",
            pptx_content.getvalue(),
            purpose="library",
        )
        self.assertEqual(
            self.manager.media_parts(
                "user-a",
                presentation_record["id"],
            )[0]["mime_type"],
            "image/jpeg",
        )

        import imageio_ffmpeg

        video_path = self.root / "synthetic.mp4"
        subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:s=64x64:d=1",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=1",
                "-shortest",
                "-c:v",
                "mpeg4",
                "-c:a",
                "aac",
                "-y",
                str(video_path),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )
        video_record = self.upload(
            "sample.mp4",
            video_path.read_bytes(),
            purpose="library",
        )
        video_parts = self.manager.media_parts("user-a", video_record["id"])
        self.assertIn("image/jpeg", [part["mime_type"] for part in video_parts])
        self.assertIn("audio/wav", [part["mime_type"] for part in video_parts])

    def test_index_search_delete_and_owner_filter(self):
        record = self.upload(
            "sales-plan.txt",
            b"Quarterly sales plan and customer follow-up.",
            purpose="knowledge",
            category="sales",
            agent_id="sales",
        )
        indexed = self.manager.add_to_knowledge("user-a", record["id"])
        self.assertTrue(indexed["knowledge_indexed"])
        self.assertEqual(
            self.manager.search("user-a", "customer follow-up", agent_id="sales")[0]["id"],
            record["id"],
        )
        self.assertEqual(self.manager.search("user-b", "customer follow-up"), [])
        context = self.manager.search_knowledge_context(
            "user-a",
            "customer follow-up",
            "sales",
        )
        self.assertIn("Quarterly sales plan", context)
        self.manager.delete_file("user-a", record["id"])
        self.assertFalse(self.knowledge.records)
        self.assertFalse(Path(record["path"]).exists())

    def test_mem0_requires_per_file_consent_and_explicit_analysis(self):
        file_without_consent = self.upload(
            "facts.txt",
            b"User lives in Tokyo.",
            purpose="library",
        )
        ai = FakeAIService(
            '{"facts":[{"key":"city","value":"Tokyo"},'
            '{"key":"password","value":"unsafe"},'
            '{"key":"account","value":"123456789012"}]}'
        )
        with self.assertRaises(FileAccessError):
            self.manager.analyze_file(
                "user-a",
                file_without_consent["id"],
                ai,
                save_facts=True,
            )
        self.assertFalse(self.memory.facts)

        file_with_consent = self.upload(
            "facts-agreed.txt",
            b"User prefers short answers.",
            purpose="library",
            allow_mem0=True,
        )
        result = self.manager.analyze_file(
            "user-a",
            file_with_consent["id"],
            ai,
            save_facts=True,
            memory_user_id="web:user-a",
        )
        self.assertEqual(
            result["saved_facts"],
            [{"key": "city", "value": "Tokyo"}],
        )
        self.assertEqual(
            self.memory.facts,
            [("web:user-a", f"file:{file_with_consent['id']}:city", "Tokyo")],
        )
        self.assertIn("User prefers short answers.", ai.prompt)

    def test_upload_rejects_mismatched_formats_and_oversized_files(self):
        with self.assertRaises(FileValidationError):
            self.upload("fake.pdf", b"not a pdf", purpose="library")
        with self.assertRaises(FileValidationError):
            self.upload(
                "large.txt",
                b"x" * (5 * 1024 * 1024 + 1),
                purpose="library",
            )
        self.assertEqual(self.manager.list_files("user-a"), [])

    def test_expired_chat_attachment_is_removed_on_access(self):
        record = self.upload(
            "temporary.txt",
            b"Short-lived chat context.",
            purpose="chat",
            chat_id="chat-a",
        )
        with self.manager._connect() as connection:
            connection.execute(
                "UPDATE files SET expires_at = ? WHERE id = ?",
                (time.time() - 1, record["id"]),
            )
        with self.assertRaises(FileNotFoundError):
            self.manager.get_file("user-a", record["id"])
        self.assertFalse(Path(record["path"]).exists())


if __name__ == "__main__":
    unittest.main()
