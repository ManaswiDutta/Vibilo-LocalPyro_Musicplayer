import os
import subprocess
import tkinter as tk
from tkinter import messagebox, filedialog
from tkinter import ttk
import pygame

SONGS_DIR = "songs"
if not os.path.exists(SONGS_DIR):
    os.makedirs(SONGS_DIR)

# Initialize pygame mixer
pygame.mixer.init()

class VibiloApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Vibilo 🎵")
        self.root.geometry("600x400")
        self.root.configure(bg="#1e1e2f")

        # Search Bar
        self.search_var = tk.StringVar()
        search_frame = tk.Frame(root, bg="#1e1e2f")
        search_frame.pack(pady=15)

        self.entry = tk.Entry(search_frame, textvariable=self.search_var, width=40, font=("Segoe UI", 12))
        self.entry.pack(side=tk.LEFT, padx=10)

        self.search_btn = tk.Button(search_frame, text="Search & Download", command=self.search_song, bg="#ff4d6d", fg="white")
        self.search_btn.pack(side=tk.LEFT)

        # Song List
        self.songs_list = tk.Listbox(root, bg="#2e2e42", fg="white", font=("Segoe UI", 11), selectbackground="#ff4d6d")
        self.songs_list.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
        self.load_songs()

        # Player Buttons
        control_frame = tk.Frame(root, bg="#1e1e2f")
        control_frame.pack(pady=10)

        self.play_btn = tk.Button(control_frame, text="▶ Play", command=self.play_song, bg="#ff4d6d", fg="white", width=10)
        self.play_btn.pack(side=tk.LEFT, padx=5)

        self.stop_btn = tk.Button(control_frame, text="⏹ Stop", command=self.stop_song, bg="#ff4d6d", fg="white", width=10)
        self.stop_btn.pack(side=tk.LEFT, padx=5)

    def load_songs(self):
        self.songs_list.delete(0, tk.END)
        for file in os.listdir(SONGS_DIR):
            if file.endswith(".mp3"):
                self.songs_list.insert(tk.END, file)

    def search_song(self):
        query = self.search_var.get().strip()
        if not query:
            messagebox.showwarning("Warning", "Please enter a song name.")
            return
        try:
            subprocess.run(["python", "fetch_songs.py", query], check=True)
            messagebox.showinfo("Downloaded", f"Song '{query}' downloaded successfully!")
            self.load_songs()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to download: {e}")

    def play_song(self):
        selection = self.songs_list.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a song to play.")
            return
        song = self.songs_list.get(selection[0])
        song_path = os.path.join(SONGS_DIR, song)
        pygame.mixer.music.load(song_path)
        pygame.mixer.music.play()

    def stop_song(self):
        pygame.mixer.music.stop()

if __name__ == "__main__":
    root = tk.Tk()
    app = VibiloApp(root)
    root.mainloop()
