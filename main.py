import sqlite3
import os
import hashlib
from getpass import getpass
from pathlib import Path
from datetime import datetime
import pandas as pd

# -------------------------------------------------
# Pfade
# -------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "lager.db")

EXPORT_DIR = Path(BASE_DIR) / "exports"
EXPORT_DIR.mkdir(exist_ok=True)

# -------------------------------------------------
# DB Helper
# -------------------------------------------------
def get_conn():
    conn = sqlite3.connect(DB_PATH)  # SQLite öffnet die Datei aus DB_PATH (conn = connection)
    conn.row_factory = sqlite3.Row   # Damit können wir später die Spaltennamen als Schlüssel verwenden (z.B. row["artikel_nummer"] statt row[0])
    return conn                      # gibt mir die offene Verbindung zurück

def hash_password(passwort: str) -> str:
    return hashlib.sha256(passwort.encode("utf-8")).hexdigest()  # Hashing des Passworts mit SHA-256, damit wir es nicht im Klartext speichern


# -------------------------------------------------
# Login (firmen_id muss existieren)
# -------------------------------------------------
def login(conn):  # conn bedeutet, die Funktion greift auf die offene Verbindung zur Datenbank zu, damit sie dort die notwendigen Abfragen durchführen kann
    print("\nLogin")
    firmen_id = input("Firmen-ID: ").strip()          # input ist die Eingabe und Firmen-ID steht in der Anzeige. Das wird an firmen_id übergeben. strip() entfernt führende und nachfolgende Leerzeichen
    benutzername = input("Benutzername: ").strip()
    passwort = getpass("Passwort: ").strip()          # getpass ist wie input, nur dass es die Eingabe nicht anzeigt

    # 1) prüfen ob firmen_id existiert
    firma = conn.execute(                             # firma ist eine Variable, die das Ergebnis der Abfrage speichert
        "SELECT id FROM firmen WHERE id = ?",         # es wird in der Tabelle "firmen" nach einer Zeile gesucht, bei der die Spalte "id" mit der eingegebenen firmen_id übereinstimmt
        (firmen_id,)                                  # Tupel mit einem Element. Komma ist nötig, damit Python es als Tupel erkennt
    ).fetchone()                                      # fetchone gibt die erste passende Zeile zurück oder None

    if not firma:
        print("Firma nicht gefunden.")
        return None

    # 2) benutzer prüfen (innerhalb der Firma)
    pw_hash = hash_password(passwort)                 # das eingegebene Passwort wird gehasht

    user = conn.execute(                              # SQL-Abfrage, um den Benutzer zu finden, der zur eingegebenen firmen_id und benutzername passt
        """
        SELECT id, benutzername, rolle, passwort_hash, firmen_id
        FROM benutzer
        WHERE firmen_id = ? AND benutzername = ?
        """,
        (firmen_id, benutzername)                     # zwei Werte für zwei Platzhalter
    ).fetchone()

    if not user:                                      # wenn kein Benutzer gefunden wurde, wird None zurückgegeben, was hier überprüft wird
        print("Benutzer nicht gefunden.")
        return None

    if user["passwort_hash"] != pw_hash:              # wenn der gespeicherte Passwort-Hash nicht mit dem Hash des eingegebenen Passworts übereinstimmt, ist das Passwort falsch
        print("Falsches Passwort.")
        return None

    print(f"Eingeloggt als {user['benutzername']} ({user['rolle']})") # gibt eine Bestätigung aus, dass der Login erfolgreich war, und zeigt den Benutzernamen und die Rolle an
    return dict(user) # dict() wandelt die Zeile, die als sqlite3.Row zurückgegeben wird, in ein normales Dictionary um, damit wir später einfacher darauf zugreifen können (z.B. user["benutzername"] statt die Speicheradresse 0x000001F3a8C4D8B0)

# -------------------------------------------------
# Benutzer anlegen (nur Admin, nur innerhalb firmen_id)
# -------------------------------------------------
def create_user(conn, session_firmen_id: str): # die Funktion benötigt die offene Verbindung zur Datenbank und die aktuelle firmen_id, damit der neue Benutzer der gleichen Firma zugeordnet wird. str sagt, das ein String erwartet wird
    print("\nNeuen Benutzer anlegen")

    benutzername = input("Benutzername: ").strip() # der Benutzername für den neuen Benutzer wird eingegeben und in der Variable benutzername gespeichert, strip entfernt führende und nachfolgende Leerzeichen
    rolle = input("Rolle (admin/mitarbeiter): ").strip().lower() # strip entfernt führende und nachfolgende Leerzeichen, lower() wandelt die Eingabe in Kleinbuchstaben um, damit die Überprüfung später einfacher ist (z.B. "Admin" oder "ADMIN" wird zu "admin")

    if rolle not in {"admin", "mitarbeiter"}:
        print("Ungültige Rolle.")
        return # wenn die eingegebene Rolle nicht "admin" oder "mitarbeiter" ist, wird eine Fehlermeldung ausgegeben und die Funktion mit return verlassen

    pw1 = getpass("Passwort: ").strip() # getpass() wird verwendet, damit die Passworteingabe nicht im Klartext angezeigt wird im Terminal, aber ist trotzdem eine Art input
    pw2 = getpass("Passwort wiederholen: ").strip()

    if pw1 != pw2:
        print("Passwörter stimmen nicht überein.")
        return

    try: #try bedeutet, führe einen Code aus, der möglicherweise einen Fehler verursachen könnte.
        conn.execute(#conn.execute schickt ein SQL-Befehl an die Datenbank, um einen neuen Benutzer in die Tabelle "benutzer" einzufügen, ohe etwas zurückzuerhalten. Wenn die Kombination aus firmen_id und benutzername bereits existiert, wird eine sqlite3.IntegrityError ausgelöst, weil es in der Datenbank eine UNIQUE-Eins-zu-Eins-Beziehung gibt.
            "INSERT INTO benutzer (firmen_id, benutzername, passwort_hash, rolle) VALUES (?, ?, ?, ?)",
            (session_firmen_id, benutzername, hash_password(pw1), rolle)
        )
        conn.commit()# commit() speichert die Änderungen endgültig in der Datenbank. Ohne commit() würde die neue Zeile nicht tatsächlich in der Datenbank gespeichert werden.
        print("Benutzer angelegt.")
    except sqlite3.IntegrityError: # except bedeutet, wenn der Code im try-Block einen Fehler vom Typ sqlite3.IntegrityError verursacht (z.B. wenn die Kombination aus firmen_id und benutzername bereits existiert, weil es in der Datenbank eine UNIQUE-Eins-zu-Eins-Beziehung gibt), dann wird der Code im except-Block ausgeführt
        print("Benutzername existiert bereits in dieser Firma.")

# -------------------------------------------------
# Artikel anzeigen (nur innerhalb firmen_id)
# -------------------------------------------------
def list_articles(conn, firmen_id: str):# die Funktion benötigt die offene Verbindung zur Datenbank und die aktuelle firmen_id, damit nur die Artikel der eigenen Firma angezeigt werden
    rows = conn.execute(""" 
        SELECT artikel_nummer, beschreibung, anzahl, meldebestand, lagernummer
        FROM artikel
        WHERE firmen_id = ?
        ORDER BY artikel_nummer
    """, (firmen_id,)).fetchall()#rows=con.execute, bedeutet, dass du Daten aus der Datenbank zurückgegeben haben willst. Die SQL-Abfrage wählt die Spalten artikel_nummer, beschreibung, anzahl, meldebestand und lagernummer aus der Tabelle artikel aus, aber nur für die Zeilen, bei denen die firmen_id mit der aktuellen firmen_id übereinstimmt. Die Ergebnisse werden nach artikel_nummer sortiert. fetchall() gibt alle passenden Zeilen als Liste zurück. Jede Zeile ist ein sqlite3.Row, auf den wir später mit den Spaltennamen zugreifen können (z.B. row["artikel_nummer"]).

    print("\nArtikel im Lager:")
    if not rows:# wenn die Liste der Zeilen leer ist, bedeutet das, dass keine Artikel gefunden wurden, und es wird eine entsprechende Nachricht ausgegeben
        print("Keine Artikel vorhanden.")
        return

    for r in rows: # Eine for Schleife die alle Artikel nacheinadner durchgeht. 1 Artikel kriegt die Variable r zugewiesen und läuft die Schleife durch, dann der nächste...
        warnung = " MELDEBESTAND!" if r["anzahl"] < r["meldebestand"] else ""
        print(f"{r['artikel_nummer']} | {r['beschreibung']} | Bestand: {r['anzahl']} | Melde: {r['meldebestand']} | Lager: {r['lagernummer']}{warnung}")

# -------------------------------------------------
# Artikel anlegen (nur innerhalb firmen_id)
# -------------------------------------------------
def create_article(conn, firmen_id: str): 
    artikel_nummer = input("Artikelnummer: ").strip() # input erwartet ein String
    beschreibung = input("Beschreibung: ").strip()
    lagernummer = input("Lagernummer: ").strip()

    try:
        anzahl = int(input("Startbestand: "))
        meldebestand = int(input("Meldebestand: ")) # int erwartet eine Ganzahl(wandelt string in Ganzzahl um), bei einem Fehler wird ein ValueError ausgelöst
    except ValueError:
        print("Ungültige Zahl.")
        return

    try:
        conn.execute("""
            INSERT INTO artikel
            (artikel_nummer, beschreibung, lagernummer, anzahl, meldebestand, firmen_id)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (artikel_nummer, beschreibung, lagernummer, anzahl, meldebestand, firmen_id))#insert Into artikel fügt einen Artikel in die Artikeltabelle in SQL ein. (artikel_nummer..) sind Python Tupel Werte die in der gleichen Reihenfolge in die ? eingesetzt werden.
        conn.commit()
        print("Artikel angelegt.")
    except sqlite3.IntegrityError:
        print("Artikelnummer existiert bereits in dieser Firma.")

# -------------------------------------------------
# Bestand ändern (nur innerhalb firmen_id)
# -------------------------------------------------
def change_stock(conn, firmen_id: str):
    artikel_nummer = input("Artikelnummer: ").strip()#eine Artikelummer wird eingegeben.

    row = conn.execute("""
        SELECT beschreibung, anzahl, meldebestand
        FROM artikel
        WHERE firmen_id = ? AND artikel_nummer = ?
    """, (firmen_id, artikel_nummer)).fetchone() #Pasender Artikel wird urückgegeben.

    if not row: #Wenn kein Artikel gefunden wurde.
        print("Artikel nicht gefunden.")
        return

    desc, qty, melde = row["beschreibung"], row["anzahl"], row["meldebestand"]#Die Werte aus den Rows, werden den Variablen des, qty und melde zugewiesen.

    print(f"\nArtikel: {desc}") #Die Beschreibung des Artikels wird ausgegeben.
    print(f"Aktueller Bestand: {qty}") #Der aktuelle Bestand des Artikels wird ausgegeben.
    print(f"Meldebestand: {melde}") #Der Meldebestand des Artikels wird ausgegeben.

    print("1 - Bestand erhöhen")
    print("2 - Bestand verringern")
    choice = input("Auswahl: ").strip() 

    try:
        menge = int(input("Menge: "))
        if menge <= 0:
            raise ValueError
    except ValueError:
        print("Ungültige Menge.")
        return

    if choice == "1":
        delta = menge #delta ist die Variable, die die Änderung des Bestands repräsentiert. Bei 1 wird addiert,bei 2 subtrahiert.
    elif choice == "2":
        delta = -menge
    else:
        print("Ungültige Auswahl.")
        return

    if qty + delta < 0:
        print("Aktion nicht möglich. Bestand würde negativ.")
        return

    new_qty = qty + delta

    conn.execute("""
        UPDATE artikel
        SET anzahl = ?
        WHERE firmen_id = ? AND artikel_nummer = ?
    """, (new_qty, firmen_id, artikel_nummer))
    conn.commit()

    print(f"Bestand aktualisiert: {qty} -> {new_qty}")

    if new_qty < melde:
        print("Meldebestand unterschritten.")

# -------------------------------------------------
# Excel Export (nur innerhalb firmen_id)
# -------------------------------------------------
def export_articles_to_excel(conn, firmen_id: str):
    df = pd.read_sql_query("""
        SELECT artikel_nummer AS Artikelnummer,
               beschreibung AS Artikelbeschreibung,
               anzahl AS Anzahl,
               meldebestand AS Meldebestand,
               lagernummer AS Lagernummer
        FROM artikel
        WHERE firmen_id = ?
        ORDER BY artikel_nummer
    """, conn, params=(firmen_id,))#pd.read_sql_query führt die SQL-Abfrage aus und gibt das Ergebnis als pandas DataFrame zurück. Die Spalten werden mit AS umbenannt, damit sie im Excel-Export besser lesbar sind. params=(firmen_id,) übergibt die aktuelle firmen_id als Parameter für die Abfrage, damit nur die Artikel der eigenen Firma exportiert werden.

    if df.empty:
        print("Keine Artikel vorhanden.")
        return

    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S") #datetime.now() gibt das aktuelle Datum und die Uhrzeit zurück. strftime() formatiert dieses Datum/Uhrzeit in einen String, der das Jahr, Monat,  Tag,  Stunde... enthält. Jeder Export kriegt seinen Zeitstempel im Dateinamen.
    file_path = EXPORT_DIR / f"artikel_export_{ts}.xlsx" #Speichert den Pfad im export Ordner mit dem Namen artikel_export_Zeitstempel.xlsx. f
    df.to_excel(file_path, index=False)#to_excel wandelt die Daten imDataFrame in eine Excel-Datei um. index=false bedeutet, dass der zeilenindex des Frames nicht exportiert wird, ist unrelevant.
    print(f"Export erstellt: {file_path}")

# -------------------------------------------------
# Rechte
# -------------------------------------------------
def can_create_article(rolle): return rolle in ("admin", "mitarbeiter")
def can_change_stock(rolle): return rolle in ("admin", "mitarbeiter")
def can_manage_users(rolle): return rolle == "admin"
def can_export_excel(rolle): return rolle in ("admin", "mitarbeiter")

# -------------------------------------------------
# Hauptprogramm
# -------------------------------------------------
def main():
    print("Lagerverwaltung gestartet")
    print(f"Datenbank: {DB_PATH}")

    with get_conn() as conn:

        user = None
        while user is None:
            user = login(conn)

        session_firmen_id = user["firmen_id"]

        while True:
            rolle = user["rolle"]

            print("\n--- Menü ---")
            print("1 - Artikel anzeigen")
            if can_create_article(rolle): print("2 - Artikel anlegen")
            if can_change_stock(rolle): print("3 - Bestand ändern")
            if can_manage_users(rolle): print("4 - Benutzer anlegen")
            if can_export_excel(rolle): print("5 - Excel Export")
            print("9 - Abmelden")
            print("0 - Beenden")

            choice = input("Auswahl: ").strip()

            if choice == "1":
                list_articles(conn, session_firmen_id)

            elif choice == "2" and can_create_article(rolle):
                create_article(conn, session_firmen_id)

            elif choice == "3" and can_change_stock(rolle):
                change_stock(conn, session_firmen_id)

            elif choice == "4" and can_manage_users(rolle):
                create_user(conn, session_firmen_id)

            elif choice == "5" and can_export_excel(rolle):
                export_articles_to_excel(conn, session_firmen_id)

            elif choice == "9":
                user = None
                while user is None:
                    user = login(conn)
                session_firmen_id = user["firmen_id"]

            elif choice == "0":
                print("Programm beendet")
                break

            else:
                print("Ungültige Auswahl.")

if __name__ == "__main__":
    main()