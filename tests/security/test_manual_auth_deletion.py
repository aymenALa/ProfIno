from pathlib import Path


def test_manual_account_workflow_has_no_auth_admin_or_direct_sql_deletion():
    route = (Path(__file__).resolve().parents[2] / "apps" / "api" / "app" / "account_routes.py").read_text(encoding="utf-8")
    assert "auth.admin" not in route
    assert "delete_user" not in route
    assert "DELETE FROM auth.users" not in route
    assert "service_role" not in route
    assert "manual_dashboard_required" in route
