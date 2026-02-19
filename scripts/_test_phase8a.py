"""
Phase 8A integration smoke test.
Run with the project venv:
  .venv\Scripts\python scripts\_test_phase8a.py
"""
import sys, os, tempfile, importlib.util, sqlite3, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)


def load_module(name, rel_path):
    path = os.path.join(ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# -----------------------------------------------------------------------
# 1. Database tables
# -----------------------------------------------------------------------
load_module("core.auth.database", os.path.join("core", "auth", "database.py"))
from core.auth.database import VaultDatabase

tmp_db = tempfile.mktemp(suffix=".db")
db = VaultDatabase(db_path=tmp_db)

conn = sqlite3.connect(tmp_db)
tables = {r[0] for r in conn.execute(
    "SELECT name FROM sqlite_master WHERE type='table'"
).fetchall()}
conn.close()

required = {"unified_credentials", "projects", "documents", "comparisons", "usage_log"}
missing = required - tables
assert not missing, f"MISSING TABLES: {missing}"
print(f"[PASS] Tables: {sorted(tables)}")

# -----------------------------------------------------------------------
# 2. LibraryManager
# -----------------------------------------------------------------------
import config
tmp_lib = tempfile.mkdtemp()
config.VAULT_LIBRARY_PATH = tmp_lib

load_module("core.library_manager", os.path.join("core", "library_manager.py"))
from core.library_manager import LibraryManager

mgr = LibraryManager(db=db, library_path=tmp_lib)

fake_pdf = b"%PDF-1.4 fake content for smoke test"
doc = mgr.upload_document(fake_pdf, "annual_report.pdf", client_id="acme")
assert doc["is_new"] is True
assert doc["status"] == "uploaded"
print(f"[PASS] upload_document: id={doc['id']}")

# Dedup
doc2 = mgr.upload_document(fake_pdf, "duplicate.pdf", client_id="acme")
assert doc2["is_new"] is False
print(f"[PASS] Dedup: is_new={doc2['is_new']}")

# Verify artifact directory was created
assert os.path.isdir(os.path.join(tmp_lib, doc["id"])), "Doc directory missing"
assert os.path.isfile(os.path.join(tmp_lib, doc["id"], "original.pdf"))
print(f"[PASS] Artifact directory created with original.pdf")

# mark_text_ready
mgr.mark_text_ready(doc["id"], page_count=42)
r = mgr.resolve_paths(doc["id"])
assert r["page_count"] == 42
assert r["capabilities"].get("text") is True
assert r["status"] == "text_ready"
print(f"[PASS] mark_text_ready: page_count={r['page_count']}")

# mark_embeddings_ready
mgr.mark_embeddings_ready(doc["id"])
r = mgr.resolve_paths(doc["id"])
assert r["capabilities"].get("embeddings") is True
assert r["status"] == "ready"
print(f"[PASS] mark_embeddings_ready")

# list_for_dropdown
dropdown = mgr.list_for_dropdown("acme")
assert len(dropdown) == 1
doc_id, label = dropdown[0]
assert "annual_report" in label
assert "42 pages" in label
print(f"[PASS] list_for_dropdown: {label}")

# rename
mgr.rename_document(doc["id"], "Annual Report 2024")
renamed = mgr.get_document(doc["id"])
assert renamed["display_name"] == "Annual Report 2024"
print(f"[PASS] rename_document: '{renamed['display_name']}'")

# comparison record
comp_id = mgr.create_comparison("acme", doc["id"], doc["id"], "visual")
assert len(comp_id) == 12
print(f"[PASS] create_comparison: {comp_id}")

# -----------------------------------------------------------------------
# 3. Usage ledger
# -----------------------------------------------------------------------
db.log_usage({
    "session_id": "sess_abc",
    "client_id": "acme",
    "document_id": doc["id"],
    "operation": "mini_audit",
    "model_provider": "alibaba_qwen",
    "model_name": "qwen-max",
    "input_tokens": 2000,
    "output_tokens": 800,
    "estimated_cost": 0.0835,
})
summary = db.get_usage_summary("acme")
assert summary[0]["total_calls"] == 1
assert abs(summary[0]["total_cost"] - 0.0835) < 0.0001
print(f"[PASS] log_usage + get_usage_summary: cost=${summary[0]['total_cost']:.4f}")

burn = db.get_daily_burn("acme", days=1)
assert len(burn) == 1
print(f"[PASS] get_daily_burn: {burn[0]['calls']} calls, ${burn[0]['cost']:.4f}")

sess = db.get_session_usage("sess_abc")
assert sess["total_tokens"] == 2800
print(f"[PASS] get_session_usage: total_tokens={sess['total_tokens']}")

# -----------------------------------------------------------------------
# 4. config.estimate_cost
# -----------------------------------------------------------------------
cost = config.estimate_cost("alibaba_qwen", "qwen-max", 2000, 800)
expected = (2000 / 1000) * 0.016 + (800 / 1000) * 0.064
assert abs(cost - expected) < 1e-8, f"{cost} vs {expected}"
print(f"[PASS] estimate_cost: ${cost:.5f}")

# unknown model falls back to _default
cost_fb = config.estimate_cost("unknown_prov", "unknown_model", 1000, 1000)
expected_fb = (1000 / 1000) * 0.010 + (1000 / 1000) * 0.030
assert abs(cost_fb - expected_fb) < 1e-8
print(f"[PASS] estimate_cost fallback: ${cost_fb:.5f}")

# -----------------------------------------------------------------------
# 5. config flags
# -----------------------------------------------------------------------
assert hasattr(config, "SHOW_DEBUG_TABS"), "SHOW_DEBUG_TABS missing"
assert config.SHOW_DEBUG_TABS is True
assert hasattr(config, "VAULT_LIBRARY_PATH"), "VAULT_LIBRARY_PATH missing"
assert hasattr(config, "VAULT_CLIENTS_DIR"), "VAULT_CLIENTS_DIR missing"
print(f"[PASS] config flags: SHOW_DEBUG_TABS={config.SHOW_DEBUG_TABS}")

# -----------------------------------------------------------------------
# Cleanup (close WAL connection before unlinking on Windows)
# -----------------------------------------------------------------------
shutil.rmtree(tmp_lib)
try:
    # VaultDatabase has no explicit close(); open a connection to checkpoint WAL
    import sqlite3 as _sq
    _c = _sq.connect(tmp_db)
    _c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    _c.close()
    os.unlink(tmp_db)
    for ext in ("-wal", "-shm"):
        p = tmp_db + ext
        if os.path.exists(p):
            os.unlink(p)
except Exception:
    pass  # temp file will be cleaned by OS on next reboot

print()
print("=" * 50)
print("  Phase 8A smoke test: ALL CHECKS PASSED")
print("=" * 50)
