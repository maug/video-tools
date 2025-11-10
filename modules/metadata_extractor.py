"""
Metadata extraction module for GPS and video information.
Supports DJI drone MP4 files and SRT telemetry files.
"""
import os
import re
import subprocess
import json
from pathlib import Path
from typing import Optional, Dict, Any, List
import srt


class MetadataExtractor:
    """Extract metadata from video files and DJI SRT files."""

    @staticmethod
    def extract_video_metadata(video_path: str) -> Dict[str, Any]:
        """
        Extract comprehensive metadata from video file using ffprobe.

        Args:
            video_path: Path to video file

        Returns:
            Dictionary with video metadata
        """
        try:
            result = subprocess.run([
                'ffprobe',
                '-v', 'quiet',
                '-print_format', 'json',
                '-show_format',
                '-show_streams',
                video_path
            ], capture_output=True, text=True, check=True)

            data = json.loads(result.stdout)

            # Extract basic info
            format_info = data.get('format', {})
            video_stream = next(
                (s for s in data.get('streams', []) if s.get('codec_type') == 'video'),
                {}
            )

            metadata = {
                'duration': float(format_info.get('duration', 0)),
                'size': int(format_info.get('size', 0)),
                'bitrate': int(format_info.get('bit_rate', 0)),
                'width': video_stream.get('width'),
                'height': video_stream.get('height'),
                'codec': video_stream.get('codec_name'),
                'fps': eval(video_stream.get('r_frame_rate', '0/1')) if '/' in str(video_stream.get('r_frame_rate', '0/1')) else 0,
                'creation_time': format_info.get('tags', {}).get('creation_time'),
            }

            return metadata

        except Exception as e:
            print(f"Warning: Could not extract video metadata: {e}")
            return {}

    @staticmethod
    def extract_gps_from_mp4_exiftool(video_path: str) -> Optional[Dict[str, float]]:
        """
        Extract GPS coordinates from MP4 using exiftool (DJI XMP tags).

        Args:
            video_path: Path to video file

        Returns:
            Dictionary with latitude, longitude, altitude or None
        """
        try:
            import exiftool

            with exiftool.ExifTool() as et:
                metadata = et.get_metadata(video_path)

                # Try different GPS tag locations
                # DJI stores GPS in XMP metadata
                latitude = (
                    metadata.get('Composite:GPSLatitude') or
                    metadata.get('XMP:GpsLatitude') or
                    metadata.get('Keys:GPSCoordinates')
                )

                longitude = (
                    metadata.get('Composite:GPSLongitude') or
                    metadata.get('XMP:GpsLongitude')
                )

                altitude = (
                    metadata.get('Composite:GPSAltitude') or
                    metadata.get('XMP:AbsoluteAltitude') or
                    metadata.get('XMP:RelativeAltitude')
                )

                if latitude and longitude:
                    gps_data = {
                        'latitude': float(latitude),
                        'longitude': float(longitude)
                    }

                    if altitude:
                        gps_data['altitude'] = float(altitude)

                    return gps_data

        except ImportError:
            print("Warning: PyExifTool not available. Install with: pip install PyExifTool")
        except Exception as e:
            print(f"Warning: Could not extract GPS from MP4: {e}")

        return None

    @staticmethod
    def extract_gps_from_mp4_ffprobe(video_path: str) -> Optional[Dict[str, float]]:
        """
        Extract GPS coordinates from MP4 using ffprobe (fallback method).

        Args:
            video_path: Path to video file

        Returns:
            Dictionary with latitude, longitude, altitude or None
        """
        try:
            result = subprocess.run([
                'ffprobe',
                '-v', 'quiet',
                '-print_format', 'json',
                '-show_format',
                video_path
            ], capture_output=True, text=True, check=True)

            data = json.loads(result.stdout)
            tags = data.get('format', {}).get('tags', {})

            # Look for location tag (ISO 6709 format: +40.7128-074.0060+020/)
            location = tags.get('location') or tags.get('com.apple.quicktime.location.ISO6709')

            if location:
                # Parse ISO 6709 format
                match = re.match(r'([+-]\d+\.\d+)([+-]\d+\.\d+)([+-]\d+\.\d+)?', location)
                if match:
                    gps_data = {
                        'latitude': float(match.group(1)),
                        'longitude': float(match.group(2))
                    }
                    if match.group(3):
                        gps_data['altitude'] = float(match.group(3))
                    return gps_data

        except Exception as e:
            print(f"Warning: Could not extract GPS via ffprobe: {e}")

        return None

    @staticmethod
    def find_srt_for_video(video_path: str) -> Optional[str]:
        """
        Find corresponding SRT file for video.

        Args:
            video_path: Path to video file

        Returns:
            Path to SRT file or None
        """
        video_path = Path(video_path)

        # Try same name with .SRT extension
        srt_path = video_path.with_suffix('.SRT')
        if srt_path.exists():
            return str(srt_path)

        # Try lowercase
        srt_path = video_path.with_suffix('.srt')
        if srt_path.exists():
            return str(srt_path)

        return None

    @staticmethod
    def parse_dji_srt(srt_path: str) -> List[Dict[str, Any]]:
        """
        Parse DJI SRT file and extract telemetry data.

        DJI SRT format contains GPS and flight data in subtitle entries.

        Args:
            srt_path: Path to SRT file

        Returns:
            List of telemetry dictionaries
        """
        try:
            with open(srt_path, 'r', encoding='utf-8', errors='ignore') as f:
                subtitles = list(srt.parse(f))

            telemetry_data = []

            for sub in subtitles:
                # Parse GPS coordinates from subtitle content
                content = sub.content

                # DJI format: [latitude: 40.712776] [longtitude: -74.005974] [altitude: 150.50]
                lat_match = re.search(r'latitude[:\s]*([+-]?\d+\.\d+)', content, re.IGNORECASE)
                lon_match = re.search(r'long?itude[:\s]*([+-]?\d+\.\d+)', content, re.IGNORECASE)
                alt_match = re.search(r'altitude[:\s]*([+-]?\d+\.\d+)', content, re.IGNORECASE)

                if lat_match and lon_match:
                    entry = {
                        'timestamp': sub.start.total_seconds(),
                        'latitude': float(lat_match.group(1)),
                        'longitude': float(lon_match.group(1)),
                    }

                    if alt_match:
                        entry['altitude'] = float(alt_match.group(1))

                    telemetry_data.append(entry)

            return telemetry_data

        except Exception as e:
            print(f"Warning: Could not parse SRT file: {e}")
            return []

    @staticmethod
    def get_representative_location(telemetry_data: List[Dict[str, Any]]) -> Optional[Dict[str, float]]:
        """
        Get a single representative GPS coordinate from telemetry.

        Uses middle of video as representative location.

        Args:
            telemetry_data: List of telemetry entries

        Returns:
            Dictionary with latitude, longitude, altitude or None
        """
        if not telemetry_data:
            return None

        # Use middle of video
        middle_idx = len(telemetry_data) // 2
        entry = telemetry_data[middle_idx]

        return {
            'latitude': entry['latitude'],
            'longitude': entry['longitude'],
            'altitude': entry.get('altitude')
        }

    @staticmethod
    def extract_gps(video_path: str) -> Optional[Dict[str, float]]:
        """
        Extract GPS coordinates from video file.

        Tries multiple methods in order of preference:
        1. DJI SRT file (most reliable)
        2. Exiftool from MP4 (DJI XMP tags)
        3. ffprobe from MP4 (ISO 6709)

        Args:
            video_path: Path to video file

        Returns:
            Dictionary with latitude, longitude, altitude or None
        """
        # Try SRT file first
        srt_path = MetadataExtractor.find_srt_for_video(video_path)
        if srt_path:
            telemetry = MetadataExtractor.parse_dji_srt(srt_path)
            if telemetry:
                gps = MetadataExtractor.get_representative_location(telemetry)
                if gps:
                    return gps

        # Try exiftool
        gps = MetadataExtractor.extract_gps_from_mp4_exiftool(video_path)
        if gps:
            return gps

        # Try ffprobe as fallback
        gps = MetadataExtractor.extract_gps_from_mp4_ffprobe(video_path)
        if gps:
            return gps

        return None

    @staticmethod
    def format_duration(seconds: float) -> str:
        """
        Format duration in seconds to human-readable string.

        Args:
            seconds: Duration in seconds

        Returns:
            Formatted string like "1h 23m 45s"
        """
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)

        parts = []
        if hours > 0:
            parts.append(f"{hours}h")
        if minutes > 0:
            parts.append(f"{minutes}m")
        if secs > 0 or not parts:
            parts.append(f"{secs}s")

        return " ".join(parts)

    @staticmethod
    def format_file_size(size_bytes: int) -> str:
        """
        Format file size in bytes to human-readable string.

        Args:
            size_bytes: Size in bytes

        Returns:
            Formatted string like "1.23 GB"
        """
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size_bytes < 1024.0:
                return f"{size_bytes:.2f} {unit}"
            size_bytes /= 1024.0
        return f"{size_bytes:.2f} PB"
