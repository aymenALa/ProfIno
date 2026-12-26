from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


MANIFEST_VERSION = "1"
MANIFEST_TOOL_ORDER = (
    "get_owned_document_metadata",
    "search_owned_documents",
    "suggest_graph_focus",
)
SAFE_ERROR_CATEGORIES = (
    "unknown_tool",
    "disabled",
    "unavailable",
    "denied",
    "invalid_input",
    "not_found",
    "provider_unavailable",
    "timeout",
    "result_too_large",
)
SUPPORTED_SCHEMA_TYPES = {"object", "array", "string", "integer", "boolean"}
FORBIDDEN_FIELD_NAMES = {
    "owner",
    "owner_id",
    "access_token",
    "refresh_token",
    "token",
    "tokens",
    "cookie",
    "cookies",
    "authorization",
    "storage_path",
    "raw_sql",
    "sql",
    "shell",
    "shell_command",
    "url",
    "code",
    "prompt",
    "raw_response",
    "response_body",
    "document_content",
    "graph_id",
    "graph_node_id",
}


class ToolManifestValidationError(ValueError):
    """Raised when an internal manifest is unsafe or incomplete."""


class ToolManifestEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=16)
    description: str = Field(min_length=1, max_length=240)
    input_schema: dict[str, Any] = Field(alias="inputSchema")
    output_schema: dict[str, Any] = Field(alias="outputSchema")
    permission_requirements: tuple[str, ...] = Field(min_length=1, max_length=8)
    default_permission_state: Literal["disabled"] = "disabled"
    timeout_ms: int = Field(gt=0, le=10_000)
    max_result_chars: int = Field(ge=1_024, le=64_000)
    max_result_items: int = Field(ge=1, le=20)
    error_categories: tuple[str, ...] = Field(min_length=1, max_length=12)

    @field_validator("error_categories")
    @classmethod
    def validate_error_categories(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(category not in SAFE_ERROR_CATEGORIES for category in value):
            raise ValueError("manifest contains an unsupported error category")
        return value


class ToolManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manifest_version: str = Field(min_length=1, max_length=16)
    tools: list[ToolManifestEntry] = Field(min_length=1, max_length=3)


def _object_schema(properties: dict[str, Any], *, required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": list(required),
    }


def _metadata_schema() -> dict[str, Any]:
    return _object_schema(
        {
            "document_id": {"type": "string", "format": "uuid", "maxLength": 36},
            "original_filename": {"type": "string", "maxLength": 255},
            "content_type": {"type": "string", "maxLength": 255},
            "size_bytes": {"type": "integer", "minimum": 0, "maximum": 104_857_600},
            "status": {"type": "string", "maxLength": 32},
            "source_type": {"type": "string", "maxLength": 32},
            "page_count": {"type": "integer", "minimum": 1, "maximum": 1_000_000},
            "created_at": {"type": "string", "maxLength": 64},
            "updated_at": {"type": "string", "maxLength": 64},
        }
    )


def build_internal_tool_manifest() -> ToolManifest:
    """Build the deterministic, disabled-by-default internal tool manifest."""

    metadata = _metadata_schema()
    entries = [
        ToolManifestEntry(
            name="get_owned_document_metadata",
            version="1",
            description="Return bounded metadata for one caller-owned document.",
            inputSchema=_object_schema({"document_id": {"type": "string", "format": "uuid", "maxLength": 36}}, required=("document_id",)),
            outputSchema=metadata,
            permission_requirements=("authenticated_caller_scope", "owned_document_access"),
            timeout_ms=2_000,
            max_result_chars=16_000,
            max_result_items=1,
            error_categories=("unknown_tool", "disabled", "denied", "invalid_input", "not_found", "timeout", "result_too_large"),
        ),
        ToolManifestEntry(
            name="search_owned_documents",
            version="1",
            description="Search bounded metadata for documents owned by the caller.",
            inputSchema=_object_schema(
                {
                    "query": {"type": "string", "maxLength": 4_000},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                    "ready_only": {"type": "boolean"},
                }
            ),
            outputSchema=_object_schema(
                {"documents": {"type": "array", "maxItems": 20, "items": metadata}}
            ),
            permission_requirements=("authenticated_caller_scope", "owned_document_search"),
            timeout_ms=2_000,
            max_result_chars=32_000,
            max_result_items=20,
            error_categories=("unknown_tool", "disabled", "denied", "invalid_input", "timeout", "result_too_large"),
        ),
        ToolManifestEntry(
            name="suggest_graph_focus",
            version="1",
            description="Suggest a safe graph focus for one caller-owned ready document.",
            inputSchema=_object_schema({"document_id": {"type": "string", "format": "uuid", "maxLength": 36}}, required=("document_id",)),
            outputSchema=_object_schema(
                {
                    "suggestion": _object_schema(
                        {
                            "available": {"type": "boolean"},
                            "document_filename": {"type": "string", "maxLength": 255},
                            "source_format": {"type": "string", "maxLength": 32},
                            "reason": {"type": "string", "maxLength": 32},
                        }
                    )
                },
                required=("suggestion",),
            ),
            permission_requirements=("authenticated_caller_scope", "owned_document_access"),
            timeout_ms=2_000,
            max_result_chars=8_000,
            max_result_items=1,
            error_categories=("unknown_tool", "disabled", "denied", "invalid_input", "not_found", "timeout", "result_too_large"),
        ),
    ]
    manifest = ToolManifest(manifest_version=MANIFEST_VERSION, tools=entries)
    validate_tool_manifest(manifest)
    return manifest


def _walk_schema(value: Any, path: str = "schema") -> list[tuple[str, Any]]:
    found: list[tuple[str, Any]] = []
    if isinstance(value, dict):
        found.extend((f"{path}.{key}", child) for key, child in value.items())
        for key, child in value.items():
            found.extend(_walk_schema(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_walk_schema(child, f"{path}[{index}]"))
    return found


def validate_tool_manifest(manifest: ToolManifest) -> ToolManifest:
    """Validate safety invariants before a manifest can be exported internally."""

    names = [entry.name for entry in manifest.tools]
    if names != list(MANIFEST_TOOL_ORDER):
        raise ToolManifestValidationError("manifest tool ordering does not match the internal allowlist")
    if len(names) != len(set(names)):
        raise ToolManifestValidationError("manifest contains duplicate tool names")
    if manifest.manifest_version != MANIFEST_VERSION:
        raise ToolManifestValidationError("manifest version is unsupported")

    for entry in manifest.tools:
        if not entry.permission_requirements or "authenticated_caller_scope" not in entry.permission_requirements:
            raise ToolManifestValidationError(f"{entry.name} is missing caller-scope permission")
        if entry.default_permission_state != "disabled":
            raise ToolManifestValidationError(f"{entry.name} is not disabled by default")
        if len(entry.description) > 240:
            raise ToolManifestValidationError(f"{entry.name} description is too long")
        if entry.input_schema.get("type") != "object" or entry.output_schema.get("type") != "object":
            raise ToolManifestValidationError(f"{entry.name} schemas must be objects")
        for schema_name, schema in (("input", entry.input_schema), ("output", entry.output_schema)):
            for path, value in _walk_schema(schema, schema_name):
                if path.rsplit(".", 1)[-1] in FORBIDDEN_FIELD_NAMES:
                    raise ToolManifestValidationError(f"{entry.name} contains a forbidden field")
                if isinstance(value, dict) and "type" in value and value["type"] not in SUPPORTED_SCHEMA_TYPES:
                    raise ToolManifestValidationError(f"{entry.name} contains an unsupported schema type")
                if isinstance(value, dict) and value.get("type") == "string" and "maxLength" not in value:
                    raise ToolManifestValidationError(f"{entry.name} contains an unbounded string")
                if isinstance(value, dict) and value.get("type") == "array" and "maxItems" not in value:
                    raise ToolManifestValidationError(f"{entry.name} contains an unbounded array")
    return manifest


def export_internal_tool_manifest() -> str:
    """Return a stable JSON document for local tests and future integration docs."""

    manifest = validate_tool_manifest(build_internal_tool_manifest())
    return json.dumps(manifest.model_dump(mode="json", by_alias=True), sort_keys=True, separators=(",", ":"))
