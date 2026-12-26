from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_privacy_controls_render_bounded_category_statuses_and_retry() -> None:
    component = (ROOT / "apps/web/components/privacy-controls.tsx").read_text(encoding="utf-8")
    client = (ROOT / "apps/web/lib/privacy-client.ts").read_text(encoding="utf-8")
    for status in ("deleted", "already_empty", "failed", "not_verified"):
        assert status in client
    assert "deleted successfully" in component
    assert "already empty" in component
    assert "could not be independently verified" in component
    assert "Retry deletion" in component
    assert "category_statuses" in client
    assert "isPermanent" in component
    assert "Privacy counts are temporarily unavailable" in component
    assert "Delete supported personal data" in component
    for sensitive in ("owner_id", "access_token", "storage_path", "password", "provider secret"):
        assert sensitive not in component


def test_privacy_controls_do_not_render_raw_provider_errors() -> None:
    component = (ROOT / "apps/web/components/privacy-controls.tsx").read_text(encoding="utf-8")
    assert "error.message" not in component
    assert "raw" not in component.lower()
