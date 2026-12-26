"""Add a real company: python -m tools.add_company CODE "Company name" manager@company.com "Manager name" [department ...]

Prints a temporary password for its first manager and the key for its camera computer (SAFESIGHT_INGEST_KEY there).
Both are shown once. The manager then adds job roles, workers, zones and more accounts. Uses SAFESIGHT_DB.
"""
import os
import re
import sys

os.environ.setdefault("SAFESIGHT_DETECT", "0")
os.environ.setdefault("SAFESIGHT_TRANSLATE", "0")

from api.auth import hash_password, readable_password  # noqa: E402
from api.live import utc_now  # noqa: E402
from api.main import db  # noqa: E402
from api.tenancy import new_ingest_key  # noqa: E402

if len(sys.argv) < 5 or not re.fullmatch(r"[A-Za-z0-9-]{2,20}", sys.argv[1]):
    sys.exit(__doc__)
code, name, email, manager = sys.argv[1].upper(), sys.argv[2], sys.argv[3].strip().lower(), sys.argv[4]
departments = sys.argv[5:] or ["General"]
password = readable_password()
with db() as conn:
    company = conn.execute("INSERT INTO companies (code, name) VALUES (?, ?)", (code, name)).lastrowid
    conn.executemany("INSERT INTO departments (company_id, name) VALUES (?, ?)", [(company, d) for d in departments])
    conn.execute("INSERT INTO users (email, name, role, password_hash, created_at, company_id, must_change_password) "
                 "VALUES (?, ?, 'project_manager', ?, ?, ?, 1)", (email, manager, hash_password(password), utc_now(), company))
    key = new_ingest_key(conn, company)
print(f"Company code (workers type this): {code}\nManager: {email}\nTemporary password: {password}\nCamera key: {key}")
