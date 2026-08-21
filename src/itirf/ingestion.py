from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
from typing import Any, Callable
from zipfile import BadZipFile, ZipFile

from itirf.contracts import (
    ClientPrincipal,
    SourceDocument,
    SourceSection,
    authorize_principal,
)


MAX_SOURCE_BYTES = 10 * 1024 * 1024
MAX_SECTIONS = 10_000
MAX_SECTION_CHARACTERS = 100_000


@dataclass(frozen=True)
class IngestedSource:
    document: SourceDocument
    sections: tuple[SourceSection, ...]

    def __post_init__(self) -> None:
        if not self.sections:
            raise ValueError("ingested source requires at least one section")
        if any(section.source_identifier != self.document.identifier for section in self.sections):
            raise ValueError("source sections must belong to the ingested document")


Parser = Callable[[bytes], tuple[tuple[str, str], ...]]


class SourceIngestionService:
    _MEDIA_TYPES = {
        ".txt": "text/plain",
        ".md": "text/markdown",
        ".csv": "text/csv",
        ".json": "application/json",
        ".yaml": "application/yaml",
        ".yml": "application/yaml",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }

    def __init__(self, client_identifier: str, principal: ClientPrincipal) -> None:
        authorize_principal(principal, client_identifier, "ontology-curator")
        self._client_identifier = client_identifier

    def ingest(
        self,
        filename: str,
        content: bytes,
        media_type: str | None = None,
    ) -> IngestedSource:
        safe_name = Path(filename).name
        if safe_name != filename or not safe_name.strip():
            raise ValueError("source filename must be a safe basename")
        extension = Path(safe_name).suffix.casefold()
        expected_media_type = self._MEDIA_TYPES.get(extension)
        if expected_media_type is None:
            raise ValueError(f"unsupported source format: {extension or '<none>'}")
        if media_type is not None and media_type.casefold() != expected_media_type.casefold():
            raise ValueError("source media type does not match filename")
        if not content:
            raise ValueError("source content must not be empty")
        if len(content) > MAX_SOURCE_BYTES:
            raise ValueError("source exceeds maximum size")

        digest = hashlib.sha256(content).hexdigest()
        source_identifier = f"source-{digest[:24]}"
        parser = self._parser(extension, safe_name)
        parsed = parser(content)
        if not parsed or len(parsed) > MAX_SECTIONS:
            raise ValueError("source produced an invalid number of sections")
        sections = tuple(
            self._section(source_identifier, index, locator, text)
            for index, (locator, text) in enumerate(parsed, start=1)
        )
        return IngestedSource(
            SourceDocument(
                source_identifier,
                self._client_identifier,
                safe_name,
                expected_media_type,
                digest,
            ),
            sections,
        )

    @staticmethod
    def _parser(extension: str, filename: str) -> Parser:
        if extension in {".txt", ".md"}:
            return lambda content: _parse_text(content, markdown=extension == ".md")
        if extension == ".csv":
            return _parse_csv
        if extension == ".json":
            return lambda content: _parse_json(content, openapi=False)
        if extension in {".yaml", ".yml"}:
            return _parse_openapi_yaml
        if extension == ".docx":
            return _parse_docx
        if extension == ".xlsx":
            return _parse_xlsx
        raise ValueError(f"unsupported source format: {filename}")

    @staticmethod
    def _section(
        source_identifier: str,
        index: int,
        locator: str,
        text: str,
    ) -> SourceSection:
        normalized = text.strip()
        if not normalized:
            raise ValueError(f"source section {locator!r} is empty")
        if len(normalized) > MAX_SECTION_CHARACTERS:
            raise ValueError(f"source section {locator!r} exceeds maximum size")
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        return SourceSection(
            f"section-{index}", source_identifier, locator, normalized, digest
        )


def _decode_text(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("source text must be UTF-8") from error


def _parse_text(content: bytes, *, markdown: bool) -> tuple[tuple[str, str], ...]:
    text = _decode_text(content)
    if not markdown:
        paragraphs = tuple(item.strip() for item in re.split(r"\n\s*\n", text) if item.strip())
        return tuple((f"paragraph:{index}", value) for index, value in enumerate(paragraphs, 1))
    sections: list[tuple[str, str]] = []
    heading = "document"
    body: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
        if match:
            if any(item.strip() for item in body):
                sections.append((f"heading:{heading}", "\n".join(body).strip()))
            heading = match.group(1).strip()
            body = []
        else:
            body.append(line)
    if any(item.strip() for item in body):
        sections.append((f"heading:{heading}", "\n".join(body).strip()))
    return tuple(sections)


def _parse_csv(content: bytes) -> tuple[tuple[str, str], ...]:
    stream = StringIO(_decode_text(content), newline="")
    reader = csv.DictReader(stream)
    if not reader.fieldnames or any(not (name or "").strip() for name in reader.fieldnames):
        raise ValueError("CSV requires non-empty column headers")
    rows = []
    for row_number, row in enumerate(reader, start=2):
        values = [f"{name}: {(row.get(name) or '').strip()}" for name in reader.fieldnames]
        rows.append((f"row:{row_number}", "\n".join(values)))
    return tuple(rows)


def _parse_json(content: bytes, *, openapi: bool) -> tuple[tuple[str, str], ...]:
    try:
        value = json.loads(_decode_text(content))
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid JSON source: {error.msg}") from error
    if openapi or (isinstance(value, dict) and ("openapi" in value or "swagger" in value)):
        return _openapi_sections(value)
    sections: list[tuple[str, str]] = []

    def visit(item: Any, path: str) -> None:
        if isinstance(item, dict):
            for key in sorted(item):
                visit(item[key], f"{path}.{key}")
        elif isinstance(item, list):
            for index, child in enumerate(item):
                visit(child, f"{path}[{index}]")
        elif item is not None:
            sections.append((path, str(item)))

    visit(value, "$")
    return tuple(sections)


def _parse_openapi_yaml(content: bytes) -> tuple[tuple[str, str], ...]:
    try:
        import yaml
    except ImportError as error:
        raise RuntimeError("PyYAML is required for OpenAPI YAML ingestion") from error
    try:
        value = yaml.safe_load(_decode_text(content))
    except yaml.YAMLError as error:
        raise ValueError("invalid OpenAPI YAML source") from error
    return _openapi_sections(value)


def _openapi_sections(value: Any) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, dict) or not ("openapi" in value or "swagger" in value):
        raise ValueError("source is not an OpenAPI document")

    def reject_remote_refs(item: Any) -> None:
        if isinstance(item, dict):
            reference = item.get("$ref")
            if isinstance(reference, str) and not reference.startswith("#/"):
                raise ValueError("remote OpenAPI references are not allowed")
            for child in item.values():
                reject_remote_refs(child)
        elif isinstance(item, list):
            for child in item:
                reject_remote_refs(child)

    reject_remote_refs(value)
    sections = []
    methods = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
    paths = value.get("paths", {})
    if not isinstance(paths, dict):
        raise ValueError("OpenAPI paths must be an object")
    for path in sorted(paths):
        operations = paths[path]
        if not isinstance(operations, dict):
            continue
        for method in sorted(methods & {str(key).casefold() for key in operations}):
            operation = operations.get(method)
            if not isinstance(operation, dict):
                continue
            context = {
                key: operation.get(key)
                for key in ("operationId", "summary", "description", "parameters", "requestBody", "responses")
                if key in operation
            }
            sections.append((f"openapi:{method.upper()} {path}", json.dumps(context, sort_keys=True)))
    if not sections:
        raise ValueError("OpenAPI document contains no operations")
    return tuple(sections)


def _validate_office_archive(content: bytes) -> None:
    try:
        with ZipFile(BytesIO(content)) as archive:
            names = tuple(name.casefold() for name in archive.namelist())
    except BadZipFile as error:
        raise ValueError("invalid Office document") from error
    forbidden = ("vbaproject.bin", "externallinks/", "oleobject")
    if any(any(fragment in name for fragment in forbidden) for name in names):
        raise ValueError("Office macros, embedded objects, and external links are not allowed")


def _parse_docx(content: bytes) -> tuple[tuple[str, str], ...]:
    _validate_office_archive(content)
    try:
        from docx import Document
    except ImportError as error:
        raise RuntimeError("python-docx is required for DOCX ingestion") from error
    document = Document(BytesIO(content))
    sections = [
        (f"paragraph:{index}", paragraph.text.strip())
        for index, paragraph in enumerate(document.paragraphs, start=1)
        if paragraph.text.strip()
    ]
    for table_index, table in enumerate(document.tables, start=1):
        for row_index, row in enumerate(table.rows, start=1):
            text = " | ".join(cell.text.strip() for cell in row.cells)
            if text.strip(" |"):
                sections.append((f"table:{table_index}:row:{row_index}", text))
    return tuple(sections)


def _parse_xlsx(content: bytes) -> tuple[tuple[str, str], ...]:
    _validate_office_archive(content)
    try:
        from openpyxl import load_workbook
    except ImportError as error:
        raise RuntimeError("openpyxl is required for XLSX ingestion") from error
    workbook = load_workbook(BytesIO(content), read_only=True, data_only=False)
    if getattr(workbook, "_external_links", ()):
        raise ValueError("Excel external links are not allowed")
    sections = []
    for worksheet in workbook.worksheets:
        for row_number, row in enumerate(worksheet.iter_rows(values_only=True), start=1):
            if any(isinstance(value, str) and value.startswith("=") for value in row):
                raise ValueError("Excel formulas are not allowed")
            values = ["" if value is None else str(value) for value in row]
            if any(value.strip() for value in values):
                sections.append((f"sheet:{worksheet.title}:row:{row_number}", " | ".join(values)))
    workbook.close()
    return tuple(sections)