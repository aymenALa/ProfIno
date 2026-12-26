from __future__ import annotations

import json

import pytest

from packages.domain.tool_manifest import (
    MANIFEST_TOOL_ORDER,
    ToolManifestValidationError,
    build_internal_tool_manifest,
    export_internal_tool_manifest,
    validate_tool_manifest,
)


def test_manifest_is_complete_ordered_bounded_and_disabled_by_default() -> None:
    manifest = build_internal_tool_manifest()

    assert [tool.name for tool in manifest.tools] == list(MANIFEST_TOOL_ORDER)
    assert all(tool.default_permission_state == "disabled" for tool in manifest.tools)
    assert all("authenticated_caller_scope" in tool.permission_requirements for tool in manifest.tools)
    assert all(tool.timeout_ms > 0 and tool.max_result_chars > 0 and tool.max_result_items > 0 for tool in manifest.tools)
    assert all(tool.description and len(tool.description) <= 240 for tool in manifest.tools)


def test_manifest_export_is_deterministic_and_mcp_shaped() -> None:
    first = export_internal_tool_manifest()
    second = export_internal_tool_manifest()
    payload = json.loads(first)

    assert first == second
    assert payload["manifest_version"] == "1"
    assert [tool["name"] for tool in payload["tools"]] == list(MANIFEST_TOOL_ORDER)
    assert all("inputSchema" in tool and "outputSchema" in tool for tool in payload["tools"])


def test_manifest_rejects_duplicate_or_reordered_tools() -> None:
    manifest = build_internal_tool_manifest()
    manifest.tools.append(manifest.tools[0].model_copy(deep=True))
    with pytest.raises(ToolManifestValidationError):
        validate_tool_manifest(manifest)

    reordered = build_internal_tool_manifest()
    reordered.tools.reverse()
    with pytest.raises(ToolManifestValidationError):
        validate_tool_manifest(reordered)


def test_manifest_rejects_forbidden_fields_and_unbounded_schema_values() -> None:
    manifest = build_internal_tool_manifest()
    manifest.tools[0].input_schema["properties"]["owner_id"] = {"type": "string", "maxLength": 64}
    with pytest.raises(ToolManifestValidationError):
        validate_tool_manifest(manifest)

    unbounded = build_internal_tool_manifest()
    unbounded.tools[0].output_schema["properties"]["unsafe"] = {"type": "string"}
    with pytest.raises(ToolManifestValidationError):
        validate_tool_manifest(unbounded)


def test_manifest_rejects_missing_permissions_limits_and_unsupported_types() -> None:
    missing_permission = build_internal_tool_manifest()
    missing_permission.tools[0].permission_requirements = ()
    with pytest.raises(ToolManifestValidationError):
        validate_tool_manifest(missing_permission)

    unsupported = build_internal_tool_manifest()
    unsupported.tools[0].input_schema["properties"]["unsafe"] = {"type": "function", "maxLength": 1}
    with pytest.raises(ToolManifestValidationError):
        validate_tool_manifest(unsupported)


def test_manifest_contains_no_sensitive_or_external_capabilities() -> None:
    payload = export_internal_tool_manifest()

    for forbidden in (
        "owner_id", "access_token", "storage_path", "raw_sql", "shell_command",
        "arbitrary_url", "prompt", "raw_response", "graph_id", "document_content",
    ):
        assert forbidden not in payload
    assert "AnythingLLM" not in payload
    assert "http://" not in payload and "https://" not in payload
