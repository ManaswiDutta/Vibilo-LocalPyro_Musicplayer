#!/usr/bin/env python3
"""
Vibilo local Tkinter app (SQLite backend + download + playback progress bar)
"""

import os
import sys
import glob
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
import pygame
from datetime import datetime
from mutagen.mp3 import MP3
from PIL import Image, ImageTk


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
    conn = sqlite3.connect(DB_PATH)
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

# --- Tkinter UI ---
class VibiloApp:
    def __init__(self, root):
        self.root = root
        root.title("Vibilo - Local Player")
        root.geometry("760x580")
        root.configure(bg="#1e1e2f")

        # --- Search bar ---
        top = tk.Frame(root, bg="#1e1e2f")
        top.pack(fill=tk.X, pady=(10, 0))
        tk.Label(top, text="Search:", fg="white", bg="#1e1e2f").pack(side=tk.LEFT, padx=(10,4))
        self.search_var = tk.StringVar()
        self.entry = tk.Entry(top, textvariable=self.search_var, width=40)
        self.entry.pack(side=tk.LEFT, padx=(0,6))
        self.entry.bind("<Return>", lambda e: self.on_search())
        tk.Button(top, text="Search", command=self.on_search, bg="#ff4d6d", fg="white").pack(side=tk.LEFT, padx=4)

        self.download_if_missing_var = tk.BooleanVar(value=True)
        tk.Checkbutton(top, text="Auto-download if missing", var=self.download_if_missing_var,
                       bg="#1e1e2f", fg="white", selectcolor="#1e1e2f").pack(side=tk.LEFT, padx=8)

        # --- Download progress bar ---
        self.download_bar = ttk.Progressbar(root, mode="indeterminate")
        self.download_bar.pack(fill=tk.X, padx=10, pady=(5,5))

        # --- Song list ---
        cols = ("Title", "Artist", "Album", "Path")
        self.tree = ttk.Treeview(root, columns=cols, show="headings", selectmode="browse")
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=150 if c != "Path" else 250, anchor=tk.W)
        self.tree.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        self.tree.bind("<Double-1>", lambda e: self.play_selected())

        # --- Playback controls ---
        ctrl = tk.Frame(root, bg="#1e1e2f")
        ctrl.pack(fill=tk.X, pady=(0,10))
        tk.Button(ctrl, text="Play", command=self.play_selected, bg="#4da3ff", fg="white", width=12).pack(side=tk.LEFT, padx=10)
        tk.Button(ctrl, text="Pause", command=self.pause_toggle, bg="#ffa726", fg="white", width=12).pack(side=tk.LEFT, padx=10)
        tk.Button(ctrl, text="Stop", command=self.stop_song, bg="#ff4d6d", fg="white", width=12).pack(side=tk.LEFT, padx=10)
        tk.Button(ctrl, text="Rescan", command=self.rescan, width=12).pack(side=tk.RIGHT, padx=10)

        # --- Song playback progress bar ---
        self.progress_var = tk.DoubleVar()
        self.progress = ttk.Scale(root, variable=self.progress_var, from_=0, to=100,
                                  orient="horizontal", length=600)
        self.progress.pack(padx=10, pady=(0,10))

        # --- Status bar ---
        self.status_var = tk.StringVar(value="Ready.")
        tk.Label(root, textvariable=self.status_var, bg="#101018", fg="#f0f0f0", anchor="w").pack(fill=tk.X, side=tk.BOTTOM)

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
            self.tree.insert("", tk.END, iid=row[0], values=(row[1], row[2], row[3], row[4]))
        conn.close()

    def on_search(self):
        q = self.search_var.get().strip()
        if not q:
            messagebox.showinfo("Info", "Please enter a search term.")
            return
        self.set_status(f"Searching for '{q}' in DB...")
        rows = search_db(q)
        self.tree.delete(*self.tree.get_children())
        if rows:
            for r in rows:
                self.tree.insert("", tk.END, iid=r[0], values=(r[1], r[2], r[3], r[4]))
            self.set_status(f"Found {len(rows)} local result(s).")
        else:
            self.set_status("No local results.")
            if self.download_if_missing_var.get():
                threading.Thread(target=self._download_thread, args=(q,), daemon=True).start()

    def _download_thread(self, query):
        self.root.after(0, self.download_bar.start)   # start spinner
        new_files = run_fetch_script(query, status_callback=self.set_status)
        self.root.after(0, self.download_bar.stop)    # stop spinner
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
    root = tk.Tk()

    app = VibiloApp(root)
    icon_image = Image.open("icon.png")
    tk_icon = ImageTk.PhotoImage(icon_image)
    root.wm_iconphoto(False, tk_icon)
    root.mainloop()
