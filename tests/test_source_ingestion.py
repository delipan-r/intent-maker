import json
from io import BytesIO
import unittest

from itirf import ClientPrincipal
from itirf.ingestion import SourceIngestionService


class SourceIngestionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = SourceIngestionService(
            "client-a",
            ClientPrincipal("client-a", "curator", ("ontology-curator",), "test"),
        )

    def test_markdown_sections_are_digest_bound(self) -> None:
        result = self.service.ingest(
            "requirements.md", b"# Claims\nSubmit a claim\n\n# Cancellation\nCancel a claim"
        )

        self.assertEqual(len(result.sections), 2)
        self.assertEqual(result.sections[0].locator, "heading:Claims")
        self.assertEqual(result.sections[0].source_identifier, result.document.identifier)
        self.assertEqual(len(result.sections[0].content_digest), 64)

    def test_csv_preserves_headers_and_row_location(self) -> None:
        result = self.service.ingest(
            "glossary.csv", b"term,definition\nclaim,request for reimbursement\n"
        )

        self.assertEqual(result.sections[0].locator, "row:2")
        self.assertIn("term: claim", result.sections[0].text)

    def test_generic_json_preserves_parent_path(self) -> None:
        result = self.service.ingest(
            "requirements.json",
            json.dumps({"claims": {"action": "submit"}}).encode(),
        )

        self.assertEqual(result.sections[0].locator, "$.claims.action")

    def test_openapi_extracts_operations_and_rejects_remote_refs(self) -> None:
        valid = {
            "openapi": "3.1.0",
            "paths": {"/claims": {"post": {"operationId": "submitClaim"}}},
        }
        result = self.service.ingest("claims.json", json.dumps(valid).encode())
        self.assertEqual(result.sections[0].locator, "openapi:POST /claims")

        invalid = {
            "openapi": "3.1.0",
            "paths": {"/claims": {"post": {"requestBody": {"$ref": "https://example.test/schema"}}}},
        }
        with self.assertRaisesRegex(ValueError, "remote OpenAPI"):
            self.service.ingest("claims.json", json.dumps(invalid).encode())

    def test_openapi_yaml_uses_safe_structured_parser(self) -> None:
        content = b"""openapi: 3.1.0
paths:
  /claims:
    post:
      operationId: submitClaim
      summary: Submit an insurance claim
"""
        result = self.service.ingest("claims.yaml", content)
        self.assertEqual(result.sections[0].locator, "openapi:POST /claims")

    def test_docx_preserves_paragraph_and_table_context(self) -> None:
        from docx import Document

        document = Document()
        document.add_paragraph("Submit an insurance claim")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "lodge"
        table.cell(0, 1).text = "submit"
        stream = BytesIO()
        document.save(stream)

        result = self.service.ingest("requirements.docx", stream.getvalue())
        self.assertEqual(result.sections[0].locator, "paragraph:1")
        self.assertEqual(result.sections[1].locator, "table:1:row:1")

    def test_xlsx_preserves_sheet_rows_and_rejects_formulas(self) -> None:
        from openpyxl import Workbook

        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "Glossary"
        worksheet.append(("term", "definition"))
        worksheet.append(("claim", "request for reimbursement"))
        stream = BytesIO()
        workbook.save(stream)
        result = self.service.ingest("glossary.xlsx", stream.getvalue())
        self.assertEqual(result.sections[1].locator, "sheet:Glossary:row:2")

        worksheet["A3"] = "=HYPERLINK(\"https://example.test\")"
        unsafe = BytesIO()
        workbook.save(unsafe)
        with self.assertRaisesRegex(ValueError, "formulas"):
            self.service.ingest("unsafe.xlsx", unsafe.getvalue())

    def test_rejects_path_traversal_and_media_type_mismatch(self) -> None:
        with self.assertRaisesRegex(ValueError, "safe basename"):
            self.service.ingest("../requirements.txt", b"Requirement")
        with self.assertRaisesRegex(ValueError, "media type"):
            self.service.ingest("requirements.txt", b"Requirement", "application/json")

    def test_requires_client_bound_curator(self) -> None:
        with self.assertRaises(PermissionError):
            SourceIngestionService(
                "client-a",
                ClientPrincipal("client-b", "curator", ("ontology-curator",), "test"),
            )


if __name__ == "__main__":
    unittest.main()