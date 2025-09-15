import sys
import subprocess
import os

song_name = sys.argv[1]
output_folder = "songs"

subprocess.run([
    "spotdl",
    song_name,
    "--output", os.path.join(output_folder, "{artist} - {title}.mp3")
])
