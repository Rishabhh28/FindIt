import sqlite3
import os
from config import Config

_CUSTOM_DATABASE = None

def set_custom_database(path: str):
    global _CUSTOM_DATABASE
    _CUSTOM_DATABASE = path

def get_db(db_path: str = None):
    target_path = db_path or _CUSTOM_DATABASE or Config.DATABASE
    conn = sqlite3.connect(target_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db(db_path: str = None):
    target_path = db_path or _CUSTOM_DATABASE or Config.DATABASE
    os.makedirs(os.path.dirname(os.path.abspath(target_path)), exist_ok=True)
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
    
    conn = get_db(target_path)
    with open(os.path.join(Config.BASE_DIR, 'schema.sql'), 'r', encoding='utf-8') as f:
        conn.executescript(f.read())

    # Migrate proof_image column if it doesn't exist
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(claims)")
    columns = [col['name'] for col in cursor.fetchall()]
    if 'proof_image' not in columns:
        cursor.execute("ALTER TABLE claims ADD COLUMN proof_image TEXT")

    conn.commit()
    conn.close()

if __name__ == '__main__':
    init_db()
    print("Database initialized successfully at:", Config.DATABASE)
