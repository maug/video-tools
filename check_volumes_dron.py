#!/usr/bin/env python3

import os
import glob
from pathlib import Path

# ANSI color codes
GREEN = '\033[92m'
RED = '\033[91m'
YELLOW = '\033[93m'
CYAN = '\033[96m'
RESET = '\033[0m'

def find_file_in_tree(target_dir, filename):
    """Find all occurrences of filename in target_dir tree"""
    matches = []
    for root, dirs, files in os.walk(target_dir):
        if filename in files:
            matches.append(os.path.join(root, filename))
    return matches

def format_size(size):
    """Format bytes to human readable"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size < 1024.0:
            return f"{size:.1f}{unit}"
        size /= 1024.0
    return f"{size:.1f}PB"

def main():
    target_dir = "/Volumes/Data/Dron"
    
    # Get all .mp4 and .MP4 files in current directory
    mp4_files = glob.glob("*.mp4") + glob.glob("*.MP4")
    
    if not mp4_files:
        print(f"{YELLOW}No .mp4 or .MP4 files found in current directory{RESET}")
        return
    
    for filename in sorted(mp4_files):
        source_size = os.path.getsize(filename)
        matches = find_file_in_tree(target_dir, filename)
        
        if matches:
            print(f"{GREEN}EXISTS:{RESET} {filename} ({format_size(source_size)})")
            for match in matches:
                target_size = os.path.getsize(match)
                if source_size == target_size:
                    print(f"  {CYAN}-> {match}{RESET}")
                else:
                    print(f"  {YELLOW}-> {match}{RESET}")
                    print(f"     {RED}WARNING: Size mismatch!{RESET} Source: {format_size(source_size)}, Target: {format_size(target_size)}")
        else:
            print(f"{RED}MISSING:{RESET} {filename} ({format_size(source_size)})")

if __name__ == "__main__":
    main()
