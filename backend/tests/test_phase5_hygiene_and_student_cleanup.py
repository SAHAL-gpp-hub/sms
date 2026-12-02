import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_removed_student_role_cleaned_across_routers_and_ui():
    router_dir = ROOT / "backend" / "app" / "routers"
    for py_path in sorted(router_dir.glob("*.py")):
        tree = ast.parse(py_path.read_text(), filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name) and func.id == "require_role":
                    roles = [
                        arg.value
                        for arg in node.args
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                    ]
                    assert "student" not in roles, f"{py_path.name} still grants require_role(..., 'student')"

    admin_users_src = (router_dir / "admin_users.py").read_text()
    assert "admin, teacher, student, or parent" not in admin_users_src
    assert '{"student", "parent"}' not in admin_users_src
    assert "Role must be student or parent" not in admin_users_src

    login_jsx = (ROOT / "frontend" / "src" / "pages" / "Login.jsx").read_text()
    assert "Parent / Student activation" not in login_jsx
    assert "StudentIcon" not in login_jsx

    portal_ctx = (ROOT / "frontend" / "src" / "layouts" / "portalContext.js").read_text()
    assert "role: 'student'" not in portal_ctx

    user_form = (ROOT / "frontend" / "src" / "pages" / "admin" / "UserForm.jsx").read_text()
    assert "value: 'student'" not in user_form
    assert "role: 'student'" not in user_form

    user_mgmt = (ROOT / "frontend" / "src" / "pages" / "admin" / "UserManagement.jsx").read_text()
    assert "student:" not in user_mgmt or "student: {" not in user_mgmt

    locust_file = (ROOT / "load_tests" / "scenarios" / "portal_login.py").read_text()
    assert "student" not in locust_file.lower()


def test_dead_html_removed_and_backup_runbook_updated():
    assert not (ROOT / "backend" / "app" / "pdf" / "test.html").exists(), "backend/app/pdf/test.html must be deleted"

    runbook = (ROOT / "docs" / "runbooks" / "backup-restore.md").read_text()
    assert "ops/backup_all.sh" in runbook
    assert "ops/restore_all.sh" in runbook
    assert "scripts/backup.sh" not in runbook
    assert "scripts/restore.sh" not in runbook
