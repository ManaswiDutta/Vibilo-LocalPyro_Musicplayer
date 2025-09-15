#!/usr/bin/env python3
"""
Vibilo local Tkinter app (SQLite backend + modern UI with ttkbootstrap)
"""

import os
import sys
import glob
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
import ttkbootstrap as tb
from ttkbootstrap.constants import *
from tkinter import messagebox
import pygame
from datetime import datetime
from mutagen.mp3 import MP3

def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

# --- Config ---
BASE_DIR = Path(__file__).resolve().parent
SONGS_DIR = BASE_DIR / "songs"
DB_PATH = BASE_DIR / "vibilo.db"
FETCH_SCRIPT = BASE_DIR / "fetch_songs.py"
PY_EXEC = sys.executable  # same Python interpreter

SONGS_DIR.mkdir(parents=True, exist_ok=True)
pygame.mixer.init()

# --- Database helpers ---
def init_db():
    conn = sqlite3.connect(resource_path(DB_PATH))
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS songs (
            id INTEGER PRIMARY KEY,
            title TEXT,
            artist TEXT,
            album TEXT,
            file_path TEXT UNIQUE,
            source TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

def add_song_to_db(fp: str, source: str = "local"):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    p = Path(fp)
    try:
        rel = str(p.relative_to(BASE_DIR))
    except Exception:
        rel = str(p)

    c.execute("SELECT id FROM songs WHERE file_path = ?", (rel,))
    if c.fetchone():
        conn.close()
        return False

    title = p.stem
    artist, album = "Unknown", ""

    if " - " in p.stem:
        left, right = p.stem.split(" - ", 1)
        artist, title = left.strip(), right.strip()

    c.execute(
        "INSERT OR IGNORE INTO songs (title, artist, album, file_path, source, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (title, artist, album, rel, source, datetime.now())
    )
    conn.commit()
    conn.close()
    return True

def scan_songs_folder():
    files = glob.glob(str(SONGS_DIR / "**" / "*.mp3"), recursive=True)
    added = 0
    for f in files:
        if add_song_to_db(f, source="local"):
            added += 1
    return added

def search_db(query: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    q = f"%{query}%"
    c.execute("SELECT id, title, artist, album, file_path FROM songs WHERE title LIKE ? OR artist LIKE ? OR album LIKE ? ORDER BY created_at DESC", (q, q, q))
    rows = c.fetchall()
    conn.close()
    return rows

# --- Download helper ---
def run_fetch_script(query: str, status_callback=None):
    before = set(glob.glob(str(SONGS_DIR / "**" / "*.mp3"), recursive=True))
    if status_callback:
        status_callback("Starting download...")

    try:
        proc = subprocess.run([PY_EXEC, str(FETCH_SCRIPT), query], capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            if status_callback:
                status_callback(f"Download error: {proc.stderr[:200]}")
        else:
            if status_callback:
                status_callback("Download complete.")
    except Exception as e:
        if status_callback:
            status_callback(f"Failed: {e}")
        return []

    time.sleep(0.5)
    after = set(glob.glob(str(SONGS_DIR / "**" / "*.mp3"), recursive=True))
    new = sorted(list(after - before), key=os.path.getmtime)
    new_rel = []
    for f in new:
        add_song_to_db(f, source="spotify")
        try:
            rel = str(Path(f).relative_to(BASE_DIR))
        except Exception:
            rel = f
        new_rel.append(rel)
    return new_rel

# --- UI Class ---
class VibiloApp:
    def __init__(self, root):
        self.root = root
        root.title("🎵 Vibilo - Local Music Player")
        root.geometry("820x600")

        # --- Header ---
        header = tb.Frame(root)
        header.pack(fill=X, pady=10)
        tb.Label(header, text="🎵 Vibilo", font=("Segoe UI", 18, "bold")).pack(side=LEFT, padx=15)
        self.status_var = tb.StringVar(value="Ready.")
        tb.Label(header, textvariable=self.status_var, bootstyle="secondary").pack(side=RIGHT, padx=15)

        # --- Search Bar ---
        search_frame = tb.Frame(root)
        search_frame.pack(fill=X, padx=15, pady=5)
        self.search_var = tb.StringVar()
        self.entry = tb.Entry(search_frame, textvariable=self.search_var, width=40)
        self.entry.pack(side=LEFT, padx=(0,10))
        self.entry.bind("<Return>", lambda e: self.on_search())
        tb.Button(search_frame, text="Search", bootstyle="success", command=self.on_search).pack(side=LEFT, padx=5)
        self.download_if_missing_var = tb.BooleanVar(value=True)
        tb.Checkbutton(search_frame, text="Auto-download if missing", variable=self.download_if_missing_var, bootstyle="round-toggle").pack(side=LEFT, padx=10)

        # --- Download Progress Bar ---
        self.download_bar = tb.Progressbar(root, mode="indeterminate")
        self.download_bar.pack(fill=X, padx=15, pady=5)

        # --- Song List ---
        cols = ("Title", "Artist", "Album", "Path")
        self.tree = tb.Treeview(root, columns=cols, show="headings", bootstyle="info")
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=160 if c != "Path" else 280, anchor="w")
        self.tree.pack(fill=BOTH, expand=True, padx=15, pady=10)
        self.tree.bind("<Double-1>", lambda e: self.play_selected())

        # --- Controls ---
        ctrl = tb.Frame(root)
        ctrl.pack(fill=X, pady=10)
        tb.Button(ctrl, text="▶ Play", bootstyle="success", width=12, command=self.play_selected).pack(side=LEFT, padx=10)
        tb.Button(ctrl, text="⏸ Pause", bootstyle="warning", width=12, command=self.pause_toggle).pack(side=LEFT, padx=10)
        tb.Button(ctrl, text="⏹ Stop", bootstyle="danger", width=12, command=self.stop_song).pack(side=LEFT, padx=10)
        tb.Button(ctrl, text="Rescan", bootstyle="info-outline", width=12, command=self.rescan).pack(side=RIGHT, padx=10)

        # --- Song Progress Bar ---
        self.progress_var = tb.DoubleVar()
        self.progress = tb.Scale(root, variable=self.progress_var, from_=0, to=100, orient="horizontal", length=700, bootstyle="info")
        self.progress.pack(padx=15, pady=(0,10))

        # --- State ---
        self.currently_playing = None
        self.paused = False
        self.song_length = 0

        # Init DB
        init_db()
        scan_songs_folder()
        self.refresh_all()

    def set_status(self, text: str):
        self.root.after(0, lambda: self.status_var.set(text))

    def rescan(self):
        added = scan_songs_folder()
        self.set_status(f"Rescan complete. {added} new file(s) added.")
        self.refresh_all()

    def refresh_all(self):
        self.tree.delete(*self.tree.get_children())
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT id, title, artist, album, file_path FROM songs ORDER BY created_at DESC")
        for row in c.fetchall():
            self.tree.insert("", "end", iid=row[0], values=(row[1], row[2], row[3], row[4]))
        conn.close()

    def on_search(self):
        q = self.search_var.get().strip()
        if not q:
            messagebox.showinfo("Info", "Please enter a search term.")
            return
        self.set_status(f"Searching for '{q}'...")
        rows = search_db(q)
        self.tree.delete(*self.tree.get_children())
        if rows:
            for r in rows:
                self.tree.insert("", "end", iid=r[0], values=(r[1], r[2], r[3], r[4]))
            self.set_status(f"Found {len(rows)} local result(s).")
        else:
            self.set_status("No local results.")
            if self.download_if_missing_var.get():
                threading.Thread(target=self._download_thread, args=(q,), daemon=True).start()

    def _download_thread(self, query):
        self.root.after(0, self.download_bar.start)
        new_files = run_fetch_script(query, status_callback=self.set_status)
        self.root.after(0, self.download_bar.stop)
        if not new_files:
            self.set_status("No files downloaded.")
            return
        self.set_status(f"Downloaded {len(new_files)} file(s).")
        self.refresh_all()

    def get_selected_path(self):
        sel = self.tree.selection()
        if not sel:
            return None
        vals = self.tree.item(sel[0], "values")
        if not vals:
            return None
        relpath = vals[3]
        p = (BASE_DIR / relpath) if not Path(relpath).is_absolute() else Path(relpath)
        return str(p)

    def play_selected(self):
        path = self.get_selected_path()
        if not path:
            messagebox.showwarning("Select", "Select a song first.")
            return
        try:
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
            self.currently_playing = path
            self.paused = False
            audio = MP3(path)
            self.song_length = audio.info.length
            self.set_status(f"Playing: {Path(path).name} ({int(self.song_length)}s)")
            self.update_progress()
        except Exception as e:
            messagebox.showerror("Playback error", f"Could not play: {e}")

    def stop_song(self):
        pygame.mixer.music.stop()
        self.currently_playing = None
        self.paused = False
        self.progress_var.set(0)
        self.set_status("Stopped.")

    def pause_toggle(self):
        if not self.currently_playing:
            return
        if not self.paused:
            pygame.mixer.music.pause()
            self.paused = True
            self.set_status("Paused.")
        else:
            pygame.mixer.music.unpause()
            self.paused = False
            self.set_status("Resumed.")

    def update_progress(self):
        if not self.currently_playing or not pygame.mixer.music.get_busy():
            self.progress_var.set(0)
            return
        pos_ms = pygame.mixer.music.get_pos()
        pos_sec = pos_ms / 1000.0
        if self.song_length > 0:
            percent = (pos_sec / self.song_length) * 100
            self.progress_var.set(percent)
        self.root.after(1000, self.update_progress)

# --- Run app ---
if __name__ == "__main__":
    root = tb.Window(themename="darkly")
    try:
        root.iconbitmap(resource_path("icon.ico"))  # use resource_path so PyInstaller finds it
    except Exception as e:
        print("Could not set icon:", e)
    app = VibiloApp(root)
    root.mainloop()

