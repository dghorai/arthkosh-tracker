# -*- coding: utf-8 -*-
"""
Created on Fri Dec 25 16:53:48 2026

@author: Debabrata Ghorai, PhD

Description:
    
This is a personal finance and budget tracking application (ArthkoshTracker). 
It monitors personal or family daily spending, monthly investments, 
and annual budgeting across needs, wants, and savings categories.

Command-Line Launcher:
    
The CLI launcher serves as the main entry point for the application. 
It supports version checks (-v / --version), forwards additional 
Streamlit CLI arguments, and launches src/streamlit_app.py with 
the project root set as the working directory.

"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from src import __version__
from src.config import BASE_DIR


STREAMLIT_APP = BASE_DIR / "src" / "streamlit_app.py"


def main_cli(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-v", "--version", action="store_true")
    args, remaining = parser.parse_known_args(argv)

    if args.version:
        print(f"Budgeting Tracker v{__version__}")
        return

    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(STREAMLIT_APP),
        *remaining,
    ]
    completed = subprocess.run(cmd, cwd=BASE_DIR, check=False)
    raise SystemExit(completed.returncode)


if __name__ == "__main__":
    main_cli()