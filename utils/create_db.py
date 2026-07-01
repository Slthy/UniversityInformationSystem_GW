import os, re, sys, pymysql
from typing import List

from utils.constants import DB_CONFIG, REQUIRED_TABLES
from utils.security import hash_password

def split_statements(sql: str) -> List[str]:
    """Split raw SQL text into executable statements after removing comments."""
    sql = re.sub(r"--[^\n]*", "", sql)
    sql = re.sub(r"#[^\n]*", "", sql)
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)

    statements = []
    for raw in sql.split(";"):
        stmt = raw.strip()
        if stmt:
            statements.append(stmt)
    return statements


def _extract_first_value(row):              # sani
    """Return the first scalar value from common cursor row shapes."""
    if row is None:
        return None                         # if row is empty, return None

    if isinstance(row, dict):
        if not row:
            return None
        return next(iter(row.values()))     # if it's a row is a dict, return the first value (ignores key name completely)

    if isinstance(row, (tuple, list)):      # if it's a tuple/list, return the first element
        return row[0] if row else None

    return row                              # it's something else


def verify_schema(cursor) -> bool:
    """Validate required tables and seed records after schema creation."""
    db_name = DB_CONFIG["database"]

    cursor.execute("SELECT DATABASE() AS db_name")
    row = cursor.fetchone()
    active_db = None

    if isinstance(row, dict):
        active_db = row.get("db_name") or row.get("DATABASE()")
        if active_db is None:
            active_db = _extract_first_value(row)
    else:
        active_db = _extract_first_value(row)

    if active_db != db_name:
        print(f"[VERIFY] Failed: connected to '{active_db}', expected '{db_name}'.")
        return False

    cursor.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = %s
        ORDER BY table_name
        """,
        (db_name,),
    )
    rows = cursor.fetchall()

    if not rows:
        print("[VERIFY] No tables found in information_schema.")
        return False

    existing_tables = set()
    for r in rows:
        if isinstance(r, dict):
            table_name = (
                r.get("table_name")
                or r.get("TABLE_NAME")          # idk why sometimes mysql want the capitalized version
                or _extract_first_value(r)
            )
        else:
            table_name = _extract_first_value(r)

        if table_name:
            existing_tables.add(table_name)

    missing = [t for t in REQUIRED_TABLES if t not in existing_tables]

    print(f"[VERIFY] Database: {active_db}")
    print(f"[VERIFY] Tables found: {len(existing_tables)}")

    if missing:
        print("[VERIFY] Missing required tables:")
        for table_name in missing:
            print(f"         - {table_name}")
        return False

    print("[VERIFY] All required tables are present.")

    seed_checks_ok = True

    cursor.execute("SELECT COUNT(*) AS cnt FROM terms")
    terms_count = _extract_first_value(cursor.fetchone())
    if terms_count != 3:
        print(f"[VERIFY] Unexpected terms count: {terms_count} (expected 3)")
        seed_checks_ok = False

    cursor.execute("SELECT COUNT(*) AS cnt FROM grades")
    grades_count = _extract_first_value(cursor.fetchone())
    if grades_count != 9:
        print(f"[VERIFY] Unexpected grades count: {grades_count} (expected 9)")
        seed_checks_ok = False

    cursor.execute("SELECT COUNT(*) AS cnt FROM users WHERE username = %s", ("admin",))
    admin_count = _extract_first_value(cursor.fetchone())
    if admin_count != 1:
        print(f"[VERIFY] Admin seed user missing or duplicated: {admin_count}")
        seed_checks_ok = False

    if seed_checks_ok:
        print("[VERIFY] Seed-data checks passed.")
    else:
        print("[VERIFY] Seed-data checks failed.")

    return seed_checks_ok


def reseed_users_with_peppered_hashes(cursor) -> None:
    """Re-hash seeded user passwords using the current peppering strategy."""
    seeded_credentials = (
        ("admin", "admin123"),
        ("student", "student123"),
        ("advisor", "advisor123"),
        ("gs", "gs123"),
        ("registrar", "registrar123"),
        ("cac", "cac123"),
        ("narahari", "narahari123"),
        ("choi", "choi123"),
        ("parmer", "parmer123"),
        ("wood", "wood123"),
        ("heller", "heller123"),
        ("billie", "billie123"),
        ("diana", "diana123"),
        ("paul", "paul123"),
        ("george", "george123"),
        ("ringop", "ringop123"),
        ("eric", "eric123"),
        ("johnl", "johnl123"),
        ("ringoa", "ringoa123"),
    )

    for username, plaintext in seeded_credentials:
        cursor.execute(
            """
            UPDATE users
            SET password_hash = %s
            WHERE username = %s
            """,
            (hash_password(plaintext), username),
        )

def run(exit_on_finish: bool = False) -> bool:
    """Execute create_db.sql, reseed credentials, verify schema, and return success."""
    sql_path = os.path.join(os.path.dirname(__file__), "create_db.sql")
    if not os.path.exists(sql_path):
        print(f"[ERROR] SQL file not found: {sql_path}")
        if exit_on_finish: # db fix
            sys.exit(1)
        return False

    print(f"[INFO]  Reading {sql_path} ...")
    with open(sql_path, "r", encoding="utf-8") as f:
        raw_sql = f.read()

    statements = split_statements(raw_sql)
    print(f"[INFO]  {len(statements)} statement(s) found.")

    conn = None
    ok = 0
    errors = 0
    verified = False

    try:
        print(f"[INFO]  Connecting to {DB_CONFIG['host']} / {DB_CONFIG['database']} ...")
        conn = pymysql.connect(**DB_CONFIG)

        with conn.cursor() as cursor:
            for i, stmt in enumerate(statements, start=1):
                try:
                    cursor.execute(stmt)
                    ok += 1
                    preview = stmt.splitlines()[0][:80]
                    print(f"  [{i:>4}] OK  — {preview}") # line no. - status - line executed
                except pymysql.Error as e:
                    errors += 1
                    preview = stmt.splitlines()[0][:80]
                    print(f"  [{i:>4}] ERR — {preview}")
                    print(f"         {e}")

            if errors:
                conn.rollback()
                print()
                print(f"[DONE]  {ok} succeeded, {errors} failed.")
                print("[WARN]  Rolled back transaction because at least one statement failed.")
                if exit_on_finish:
                    sys.exit(1)
                return False

            conn.commit()
            print("[INFO]  Transaction committed successfully.")

            reseed_users_with_peppered_hashes(cursor)
            conn.commit()
            print("[INFO]  Seeded user password hashes refreshed with salt+pepper.")

            verified = verify_schema(cursor)

    except pymysql.OperationalError as e:
        print(f"[ERROR] Could not connect to database: {e}")
        if exit_on_finish:
            sys.exit(1)
        return False
    except pymysql.Error as e:
        print(f"[ERROR] Database error: {e}")
        if conn:
            conn.rollback()
        if exit_on_finish:
            sys.exit(1)
        return False
    finally:
        if conn:
            conn.close()

    print()
    print(f"[DONE]  {ok} succeeded, {errors} failed.")

    if not verified:
        print("[FAIL] SQL file executed, but schema verification failed.")
        if exit_on_finish:
            sys.exit(1)
        return False

    print("[SUCCESS] SQL file was processed successfully by AWS RDS and verified.")
    if exit_on_finish:
        sys.exit(0)
    return True


if __name__ == "__main__":
    run(exit_on_finish=True)
