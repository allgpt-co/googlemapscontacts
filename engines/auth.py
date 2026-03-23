"""API key authentication + audit trail."""
import sys, os, hashlib, secrets, time
from datetime import datetime
from functools import wraps
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import get_connection

def init_auth_tables():
    conn = get_connection()
    conn.execute("""CREATE TABLE IF NOT EXISTS api_keys (
        key_id INTEGER PRIMARY KEY AUTOINCREMENT, key_hash TEXT UNIQUE, key_prefix TEXT,
        name TEXT, role TEXT DEFAULT 'reader', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_used_at TIMESTAMP, is_active BOOLEAN DEFAULT TRUE)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS audit_log (
        log_id INTEGER PRIMARY KEY AUTOINCREMENT, api_key_prefix TEXT, endpoint TEXT,
        method TEXT, params_json TEXT, status_code INTEGER, response_time_ms REAL,
        ip_address TEXT, timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.commit()

def generate_api_key(name, role="reader"):
    init_auth_tables()
    key = secrets.token_hex(32)
    key_hash = hashlib.sha256(key.encode()).hexdigest()
    key_prefix = key[:8]
    conn = get_connection()
    conn.execute("INSERT INTO api_keys (key_hash, key_prefix, name, role) VALUES (?, ?, ?, ?)",
                 (key_hash, key_prefix, name, role))
    conn.commit()
    return key

def validate_api_key(key):
    if not key:
        return None
    init_auth_tables()
    key_hash = hashlib.sha256(key.encode()).hexdigest()
    conn = get_connection()
    row = conn.execute("SELECT key_id, name, role, key_prefix FROM api_keys WHERE key_hash = ? AND is_active = TRUE", (key_hash,)).fetchone()
    if row:
        conn.execute("UPDATE api_keys SET last_used_at = ? WHERE key_id = ?", (datetime.utcnow().isoformat(), row[0]))
        conn.commit()
        return {"key_id": row[0], "name": row[1], "role": row[2], "key_prefix": row[3]}
    return None

ROLE_HIERARCHY = {"admin": 3, "writer": 2, "reader": 1}

def check_role(user_role, required_role):
    return ROLE_HIERARCHY.get(user_role, 0) >= ROLE_HIERARCHY.get(required_role, 0)

def log_api_access(key_prefix, endpoint, method, params, status_code, response_time_ms, ip):
    try:
        init_auth_tables()
        conn = get_connection()
        conn.execute("INSERT INTO audit_log (api_key_prefix, endpoint, method, params_json, status_code, response_time_ms, ip_address) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (key_prefix, endpoint, method, str(params)[:500], status_code, response_time_ms, ip))
        conn.commit()
    except Exception:
        pass

def get_audit_log(limit=100, key_prefix=None, endpoint=None):
    init_auth_tables()
    conn = get_connection()
    sql = "SELECT * FROM audit_log WHERE 1=1"
    params = []
    if key_prefix:
        sql += " AND api_key_prefix = ?"
        params.append(key_prefix)
    if endpoint:
        sql += " AND endpoint LIKE ?"
        params.append(f"%{endpoint}%")
    sql += " ORDER BY timestamp DESC LIMIT ?"
    params.append(limit)
    return [dict(r) for r in conn.execute(sql, params).fetchall()]

def list_api_keys():
    init_auth_tables()
    conn = get_connection()
    rows = conn.execute("SELECT key_id, key_prefix, name, role, created_at, last_used_at, is_active FROM api_keys ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]

def revoke_api_key(key_id):
    init_auth_tables()
    conn = get_connection()
    conn.execute("UPDATE api_keys SET is_active = FALSE WHERE key_id = ?", (key_id,))
    conn.commit()
    return True

if __name__ == "__main__":
    init_auth_tables()
    key = generate_api_key("test-key", "admin")
    print(f"Generated key: {key[:16]}...")
    user = validate_api_key(key)
    print(f"Validated: {user}")
    keys = list_api_keys()
    print(f"Total keys: {len(keys)}")
