"""Where the project's own files are: the rulebook, the pictures, the access file, the data folder."""

from pathlib import Path

# src/shalamar/paths.py -> the project folder, which holds knowledge/, media/, config/, data/.
ROOT = Path(__file__).resolve().parents[2]
