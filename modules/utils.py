"""
Utility functions for the YouTube uploader.
"""
import os
import hashlib
from pathlib import Path
from typing import List
from datetime import datetime


def get_mp4_files(directory: str) -> List[str]:
    """
    Get all MP4 files in directory.

    Args:
        directory: Directory path to scan

    Returns:
        List of absolute paths to MP4 files
    """
    directory = Path(directory)
    mp4_files = []

    for file_path in directory.glob('*.mp4'):
        if file_path.is_file():
            mp4_files.append(str(file_path.absolute()))

    for file_path in directory.glob('*.MP4'):
        if file_path.is_file():
            mp4_files.append(str(file_path.absolute()))

    return sorted(set(mp4_files))


def calculate_file_hash(file_path: str, chunk_size: int = 8192) -> str:
    """
    Calculate SHA256 hash of file.

    Args:
        file_path: Path to file
        chunk_size: Size of chunks to read

    Returns:
        Hex string of SHA256 hash
    """
    sha256 = hashlib.sha256()

    with open(file_path, 'rb') as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            sha256.update(chunk)

    return sha256.hexdigest()


def format_video_description(video_metadata: dict, gps_data: dict = None,
                            location_name: str = None) -> str:
    """
    Format video description with metadata.

    Args:
        video_metadata: Video metadata dictionary
        gps_data: GPS coordinates dictionary
        location_name: Human-readable location name

    Returns:
        Formatted description string
    """
    lines = []

    # Location info
    if location_name:
        lines.append(f"Location: {location_name}")

    if gps_data:
        lat = gps_data.get('latitude')
        lon = gps_data.get('longitude')
        alt = gps_data.get('altitude')

        if lat and lon:
            lines.append(f"GPS Coordinates: {lat:.6f}, {lon:.6f}")
        if alt:
            lines.append(f"Altitude: {alt:.1f}m")

    lines.append("")  # Empty line

    # Video technical details
    if video_metadata.get('creation_time'):
        try:
            # Parse ISO 8601 datetime
            dt = datetime.fromisoformat(video_metadata['creation_time'].replace('Z', '+00:00'))
            lines.append(f"Recorded: {dt.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        except:
            lines.append(f"Recorded: {video_metadata['creation_time']}")

    if video_metadata.get('duration'):
        from modules.metadata_extractor import MetadataExtractor
        duration_str = MetadataExtractor.format_duration(video_metadata['duration'])
        lines.append(f"Duration: {duration_str}")

    if video_metadata.get('width') and video_metadata.get('height'):
        lines.append(f"Resolution: {video_metadata['width']}x{video_metadata['height']}")

    if video_metadata.get('fps'):
        lines.append(f"Frame Rate: {video_metadata['fps']:.1f} fps")

    if video_metadata.get('size'):
        from modules.metadata_extractor import MetadataExtractor
        size_str = MetadataExtractor.format_file_size(video_metadata['size'])
        lines.append(f"File Size: {size_str}")

    return "\n".join(lines)


def format_video_title(filename: str, location_name: str = None) -> str:
    """
    Format video title with optional location.

    Format: "filename - [Location]" or just "filename"

    Args:
        filename: Original filename (without extension)
        location_name: Human-readable location name

    Returns:
        Formatted title string
    """
    # Remove extension if present
    if filename.endswith('.mp4') or filename.endswith('.MP4'):
        filename = filename[:-4]

    if location_name:
        return f"{filename} - [{location_name}]"
    else:
        return filename


def sanitize_filename(filename: str) -> str:
    """
    Sanitize filename by removing invalid characters.

    Args:
        filename: Original filename

    Returns:
        Sanitized filename
    """
    # Remove invalid characters for most filesystems
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        filename = filename.replace(char, '_')

    return filename


def print_stats(stats: dict):
    """
    Print upload statistics.

    Args:
        stats: Statistics dictionary from database
    """
    print("\n" + "="*50)
    print("Upload Statistics")
    print("="*50)
    print(f"Completed: {stats.get('completed', 0)}")
    print(f"Pending:   {stats.get('pending', 0)}")
    print(f"Uploading: {stats.get('uploading', 0)}")
    print(f"Failed:    {stats.get('failed', 0)}")
    print("="*50 + "\n")


def confirm_action(prompt: str) -> bool:
    """
    Ask user for confirmation.

    Args:
        prompt: Prompt message

    Returns:
        True if user confirms, False otherwise
    """
    while True:
        response = input(f"{prompt} (y/n): ").strip().lower()
        if response in ('y', 'yes'):
            return True
        elif response in ('n', 'no'):
            return False
        else:
            print("Please enter 'y' or 'n'")
