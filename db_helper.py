import sqlite3
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "lager.db")

def check_tables():
    """Zeigt alle Tabellen in der Datenbank an"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = cursor.fetchall()
    
    print("📊 Tabellen in der Datenbank:")
    if tables:
        for table in tables:
            print(f"  - {table[0]}")
    else:
        print("  (keine Tabellen vorhanden)")
    
    conn.close()

def check_schema(table_name):
    """Zeigt die Spalten einer Tabelle an"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute(f"PRAGMA table_info({table_name})")
    columns = cursor.fetchall()
    
    print(f"\n📋 Spalten in Tabelle '{table_name}':")
    for col in columns:
        print(f"  - {col[1]} ({col[2]})")
    
    conn.close()

if __name__ == "__main__":
    check_tables()
    check_schema("Artikel")