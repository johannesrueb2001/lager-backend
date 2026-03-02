# api.py – FastAPI + SQLite (lager.db) mit deutschen Tabellen/Spalten
from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from typing import Optional, List, Dict
import sqlite3
import os
import hashlib
import uuid
from contextlib import asynccontextmanager

# -------------------------------------------------
# Pfade
# -------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "lager.db")

# -------------------------------------------------
# Security
# -------------------------------------------------
security = HTTPBearer()

# Token-Speicher (für Projekt ok)
TOKENS: Dict[str, Dict] = {}

# -------------------------------------------------
# DB Helper
# -------------------------------------------------
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)  # erlaubt mehrere Requests/Threads
    conn.row_factory = sqlite3.Row  # Zugriff über Spaltennamen, z.B. row["benutzername"]
    return conn

def hash_password(passwort: str) -> str:
    return hashlib.sha256(passwort.encode("utf-8")).hexdigest()

# -------------------------------------------------
# Tabellen sicherstellen (optional)
# Passt zu deinem Screenshot: firmen, benutzer, artikel
# -------------------------------------------------
def ensure_tables():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS firmen (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS benutzer (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                benutzername TEXT NOT NULL,
                passwort_hash TEXT NOT NULL,
                rolle TEXT NOT NULL,
                firmen_id TEXT NOT NULL,
                UNIQUE(firmen_id, benutzername),
                FOREIGN KEY (firmen_id) REFERENCES firmen(id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS artikel (
                artikel_nummer TEXT NOT NULL,
                anzahl INTEGER NOT NULL DEFAULT 0 CHECK(anzahl >= 0),
                beschreibung TEXT,
                lagernummer TEXT NOT NULL,
                meldebestand INTEGER NOT NULL DEFAULT 0 CHECK(meldebestand >= 0),
                firmen_id TEXT NOT NULL,
                UNIQUE(firmen_id, artikel_nummer),
                FOREIGN KEY (firmen_id) REFERENCES firmen(id)
            )
        """)
        conn.commit()

# -------------------------------------------------
# Auth Helper
# -------------------------------------------------
def get_current_user(creds: HTTPAuthorizationCredentials = Depends(security)):
    token = creds.credentials
    user = TOKENS.get(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user

def require_admin(user=Depends(get_current_user)):
    if user["rolle"] != "admin":
        raise HTTPException(status_code=403, detail="Admin required")
    return user

# -------------------------------------------------
# Models (Deutsch)
# -------------------------------------------------
class LoginIn(BaseModel):
    firmen_id: str
    benutzername: str
    passwort: str

class LoginOut(BaseModel):
    token: str
    benutzername: str
    rolle: str
    firmen_id: str

class BenutzerCreate(BaseModel):
    benutzername: str
    passwort: str = Field(min_length=4)
    rolle: str  # admin | mitarbeiter

class BenutzerOut(BaseModel):
    id: int
    benutzername: str
    rolle: str
    firmen_id: str

class ArtikelIn(BaseModel):
    artikel_nummer: str
    beschreibung: Optional[str] = None
    lagernummer: str
    anzahl: int = Field(ge=0)
    meldebestand: int = Field(ge=0)

class ArtikelUpdate(BaseModel):
    beschreibung: Optional[str] = None
    lagernummer: Optional[str] = None
    anzahl: Optional[int] = Field(default=None, ge=0)
    meldebestand: Optional[int] = Field(default=None, ge=0)

class BestandAendern(BaseModel):
    delta: int

# -------------------------------------------------
# Startup
# -------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_tables()
    yield

app = FastAPI(title="Lagerverwaltung API", lifespan=lifespan)

# -------------------------------------------------
# Health
# -------------------------------------------------
@app.get("/ping")
def ping():
    return {"status": "ok"}

# -------------------------------------------------
# Login
# -------------------------------------------------
@app.post("/login", response_model=LoginOut)
def login(data: LoginIn):
    firmen_id = data.firmen_id.strip()
    benutzername = data.benutzername.strip()

    with get_conn() as conn:
        # 1) Firma prüfen
        firma = conn.execute(
            "SELECT id FROM firmen WHERE id = ?",
            (firmen_id,)
        ).fetchone()
        if not firma:
            raise HTTPException(status_code=400, detail="Firma nicht gefunden")

        # 2) Benutzer prüfen
        user = conn.execute(
            """
            SELECT id, benutzername, rolle, passwort_hash, firmen_id
            FROM benutzer
            WHERE firmen_id = ? AND benutzername = ?
            """,
            (firmen_id, benutzername)
        ).fetchone()

        if not user:
            raise HTTPException(status_code=401, detail="Benutzer nicht gefunden")

        if user["passwort_hash"] != hash_password(data.passwort):
            raise HTTPException(status_code=401, detail="Falsches Passwort")

        token = uuid.uuid4().hex
        TOKENS[token] = {
            "id": user["id"],
            "benutzername": user["benutzername"],
            "rolle": user["rolle"],
            "firmen_id": user["firmen_id"],
        }

        return {
            "token": token,
            "benutzername": user["benutzername"],
            "rolle": user["rolle"],
            "firmen_id": user["firmen_id"],
        }

# -------------------------------------------------
# Benutzer (Admin) – immer nur innerhalb der eigenen Firma
# -------------------------------------------------
@app.post("/benutzer", response_model=BenutzerOut)
def benutzer_anlegen(data: BenutzerCreate, admin=Depends(require_admin)):
    rolle = data.rolle.lower().strip()
    if rolle not in {"admin", "mitarbeiter"}:
        raise HTTPException(status_code=400, detail="Ungültige Rolle")

    firmen_id = admin["firmen_id"]
    benutzername = data.benutzername.strip()

    with get_conn() as conn:
        try:
            conn.execute(
                """
                INSERT INTO benutzer (firmen_id, benutzername, passwort_hash, rolle)
                VALUES (?, ?, ?, ?)
                """,
                (firmen_id, benutzername, hash_password(data.passwort), rolle)
            )
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Benutzername existiert bereits in dieser Firma")

        row = conn.execute(
            """
            SELECT id, benutzername, rolle, firmen_id
            FROM benutzer
            WHERE firmen_id = ? AND benutzername = ?
            """,
            (firmen_id, benutzername)
        ).fetchone()

        return dict(row)

@app.get("/benutzer", response_model=List[BenutzerOut])
def benutzer_liste(admin=Depends(require_admin)):
    firmen_id = admin["firmen_id"]
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, benutzername, rolle, firmen_id
            FROM benutzer
            WHERE firmen_id = ?
            ORDER BY benutzername
            """,
            (firmen_id,)
        ).fetchall()
        return [dict(r) for r in rows]

# -------------------------------------------------
# Artikel (immer gefiltert nach firmen_id aus Token)
# -------------------------------------------------
@app.get("/artikel")
def artikel_liste(user=Depends(get_current_user)):
    firmen_id = user["firmen_id"]
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT artikel_nummer, beschreibung, lagernummer, anzahl, meldebestand, firmen_id
            FROM artikel
            WHERE firmen_id = ?
            ORDER BY artikel_nummer
        """, (firmen_id,)).fetchall()
        return [dict(r) for r in rows]

@app.post("/artikel")
def artikel_anlegen(data: ArtikelIn, user=Depends(get_current_user)):
    firmen_id = user["firmen_id"]
    with get_conn() as conn:
        try:
            conn.execute("""
                INSERT INTO artikel
                (artikel_nummer, beschreibung, lagernummer, anzahl, meldebestand, firmen_id)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                data.artikel_nummer.strip(),
                data.beschreibung,
                data.lagernummer.strip(),
                data.anzahl,
                data.meldebestand,
                firmen_id
            ))
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Artikelnummer existiert bereits in dieser Firma")

        row = conn.execute(
            """
            SELECT artikel_nummer, beschreibung, lagernummer, anzahl, meldebestand, firmen_id
            FROM artikel
            WHERE firmen_id = ? AND artikel_nummer = ?
            """,
            (firmen_id, data.artikel_nummer.strip())
        ).fetchone()
        return dict(row)

@app.put("/artikel/{artikel_nummer}")
def artikel_aendern(artikel_nummer: str, patch: ArtikelUpdate, user=Depends(get_current_user)):
    firmen_id = user["firmen_id"]
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT artikel_nummer, beschreibung, lagernummer, anzahl, meldebestand, firmen_id
            FROM artikel
            WHERE firmen_id = ? AND artikel_nummer = ?
            """,
            (firmen_id, artikel_nummer)
        ).fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Artikel nicht gefunden")

        values = dict(row)
        for k, v in patch.dict(exclude_unset=True).items():
            values[k] = v

        conn.execute("""
            UPDATE artikel
            SET beschreibung = ?, lagernummer = ?, anzahl = ?, meldebestand = ?
            WHERE firmen_id = ? AND artikel_nummer = ?
        """, (
            values.get("beschreibung"),
            values.get("lagernummer"),
            values.get("anzahl"),
            values.get("meldebestand"),
            firmen_id,
            artikel_nummer
        ))
        conn.commit()

        updated = conn.execute(
            """
            SELECT artikel_nummer, beschreibung, lagernummer, anzahl, meldebestand, firmen_id
            FROM artikel
            WHERE firmen_id = ? AND artikel_nummer = ?
            """,
            (firmen_id, artikel_nummer)
        ).fetchone()

        return dict(updated)

@app.post("/artikel/{artikel_nummer}/bestand")
def bestand_aendern(artikel_nummer: str, change: BestandAendern, user=Depends(get_current_user)):
    firmen_id = user["firmen_id"]
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT anzahl, meldebestand
            FROM artikel
            WHERE firmen_id = ? AND artikel_nummer = ?
            """,
            (firmen_id, artikel_nummer)
        ).fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Artikel nicht gefunden")

        neu = row["anzahl"] + change.delta
        if neu < 0:
            raise HTTPException(status_code=400, detail="Bestand darf nicht negativ werden")

        conn.execute(
            """
            UPDATE artikel
            SET anzahl = ?
            WHERE firmen_id = ? AND artikel_nummer = ?
            """,
            (neu, firmen_id, artikel_nummer)
        )
        conn.commit()

        updated = conn.execute(
            """
            SELECT artikel_nummer, beschreibung, lagernummer, anzahl, meldebestand, firmen_id
            FROM artikel
            WHERE firmen_id = ? AND artikel_nummer = ?
            """,
            (firmen_id, artikel_nummer)
        ).fetchone()

        return dict(updated)

@app.delete("/artikel/{artikel_nummer}")
def artikel_loeschen(artikel_nummer: str, admin=Depends(require_admin)):
    firmen_id = admin["firmen_id"]
    with get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM artikel WHERE firmen_id = ? AND artikel_nummer = ?",
            (firmen_id, artikel_nummer)
        )
        conn.commit()

        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Artikel nicht gefunden")
        return {"ok": True}