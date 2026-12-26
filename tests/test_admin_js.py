# ============================================================
# TESTS: the real admin JavaScript (frontend/static/js/kb-quality.js) executed in jsdom against pages rendered by the real templates.
# Needs Node + jsdom:  cd tests/js && npm install     (skipped, with a reason, when they are not available)
# ============================================================
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.knowledge import kb_quality as kq
from tests.helpers import supervisor_user
from tests.test_kb_phase2 import mk

JS_DIR = Path(__file__).parent / "js"


def _jsdom_available():
    if not shutil.which("node"):
        return False
    env = dict(os.environ, NODE_PATH=os.environ.get("NODE_PATH", ""))
    return subprocess.run(["node", "-e", "require('jsdom')"], cwd=JS_DIR, env=env, capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not _jsdom_available(), reason="node + jsdom not installed (cd tests/js && npm install)")


def test_kb_quality_js_behaves_against_the_real_rendered_pages(ctx, tmp_path):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    for code in ("KBX001", "KBX002"):
        mk(db, admin, code, f"Vole rule {code}", f"vole rule {code}", flags=[(kq.CONFLICT, "kbx|vole"), (kq.SYNTHETIC, ""), (kq.GENERIC, ""), (kq.OVERDUE, "")],
           steps="Step 1: Open the relevant portal for vole")
    db.add(kq.PolicyReviewFlag(policy_code="KBX001", flag_type=kq.GENERIC, group_key="x", detail="steps are generic"))
    db.commit()
    adm = ctx.client("ADM0001")
    (tmp_path / "policy.html").write_text(adm.get("/admin/knowledge-quality/policy/KBX001").get_data(as_text=True))
    (tmp_path / "group.html").write_text(adm.get("/admin/knowledge-quality/group?key=kbx%7Cvole").get_data(as_text=True))
    (tmp_path / "index.html").write_text(adm.get("/admin/knowledge-quality").get_data(as_text=True))
    r = subprocess.run(["node", "kb_quality.test.js", str(tmp_path)], cwd=JS_DIR, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "7 JS checks passed" in r.stdout
