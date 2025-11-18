#!/usr/bin/env python3
"""
YouTube Uploader for DJI Drone Videos

Uploads MP4 files to YouTube with:
- Rate-limited uploads
- Resumable upload support
- GPS extraction from videos and SRT files
- Reverse geocoding for location names
- SQLite-based progress tracking
"""
import argparse
import os
import sys
from pathlib import Path
import signal

from modules.database import UploadDatabase
from modules.youtube_api import YouTubeUploader
from modules.metadata_extractor import MetadataExtractor
from modules.geocoder import ReverseGeocoder
from modules.utils import (
    get_mp4_files, format_video_title, format_video_description, print_stats
)


class UploadManager:
    """Manages the upload process for multiple videos."""

    def __init__(self, directory: str, credentials_path: str, rate_limit_mb: float,
                 db_path: str = 'upload_state.db', use_1password: bool = False,
                 onepassword_item: str = None):
        """
        Initialize upload manager.

        Args:
            directory: Directory containing MP4 files
            credentials_path: Path to YouTube OAuth credentials
            rate_limit_mb: Upload rate limit in MB/s
            db_path: Path to SQLite database
            use_1password: Whether to fetch credentials from 1Password
            onepassword_item: Name of 1Password item (uses default if not specified)
        """
        self.directory = directory
        self.credentials_path = credentials_path
        self.rate_limit_mb = rate_limit_mb
        self.db_path = db_path

        self.db = UploadDatabase(db_path)
        self.uploader = YouTubeUploader(
            credentials_path,
            rate_limit_mb=rate_limit_mb,
            use_1password=use_1password,
            onepassword_item=onepassword_item
        )
        self.geocoder = ReverseGeocoder()
        self.metadata_extractor = MetadataExtractor()

        self.interrupted = False
        self.interrupt_count = 0
        self.last_interrupt_time = 0

        # Setup signal handler for graceful interruption
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

    def _signal_handler(self, signum, frame):
        """Handle interrupt signals with graceful shutdown support."""
        import time

        current_time = time.time()
        time_since_last = current_time - self.last_interrupt_time

        # If second interrupt within 2 seconds, force quit
        if self.interrupt_count > 0 and time_since_last < 2.0:
            print("\n\nForce quit! Upload progress has been saved.")
            print("Run the script again to resume from where you left off.")
            raise KeyboardInterrupt("Forced termination")

        # First interrupt - graceful shutdown
        self.interrupt_count += 1
        self.last_interrupt_time = current_time
        self.interrupted = True

        print("\n\nInterrupt received. Finishing current upload...")
        print("(Press Ctrl+C again within 2 seconds to force quit)")

    def scan_and_register_videos(self):
        """Scan directory for MP4 files and register them in database."""
        print(f"Scanning directory: {self.directory}")
        mp4_files = get_mp4_files(self.directory)

        if not mp4_files:
            print("No MP4 files found in directory.")
            return

        print(f"Found {len(mp4_files)} MP4 file(s)")

        # Register files in database if not already present
        for file_path in mp4_files:
            existing = self.db.get_upload(file_path)
            if not existing:
                file_size = os.path.getsize(file_path)
                self.db.add_or_update_upload(
                    file_path,
                    file_size=file_size,
                    status='pending'
                )
                print(f"  Registered: {Path(file_path).name}")

    def process_video(self, file_path: str, upload_record: dict) -> bool:
        """
        Process and upload a single video.

        Args:
            file_path: Path to video file
            upload_record: Database record for this upload

        Returns:
            True if successful, False otherwise
        """
        filename = Path(file_path).name
        print(f"\n{'='*60}")
        print(f"Processing: {filename}")
        print(f"{'='*60}")

        # Extract video metadata
        print("Extracting video metadata...")
        video_metadata = self.metadata_extractor.extract_video_metadata(file_path)

        # Extract GPS coordinates
        print("Extracting GPS coordinates...")
        gps_data = self.metadata_extractor.extract_gps(file_path)

        location_name = None
        if gps_data:
            print(f"GPS found: {gps_data['latitude']:.6f}, {gps_data['longitude']:.6f}")

            # Save GPS to database
            self.db.add_or_update_upload(
                file_path,
                latitude=gps_data['latitude'],
                longitude=gps_data['longitude'],
                altitude=gps_data.get('altitude')
            )

            # Reverse geocode (only when ready to upload, respecting rate limit)
            print("Looking up location name...")
            location_info = self.geocoder.reverse_geocode(
                gps_data['latitude'],
                gps_data['longitude']
            )

            if location_info:
                location_name = location_info['formatted']
                print(f"Location: {location_name}")

                # Save location to database
                self.db.add_or_update_upload(
                    file_path,
                    location_name=location_name
                )
        else:
            print("No GPS data found in video or SRT file")

        # Format title and description
        title = format_video_title(filename, location_name)
        description = format_video_description(video_metadata, gps_data, location_name)

        print(f"\nTitle: {title}")
        print(f"Description:\n{description}\n")

        # Save metadata to database
        self.db.add_or_update_upload(
            file_path,
            title=title,
            description=description
        )

        # Upload video
        max_attempts = 2
        attempt = 0

        while attempt < max_attempts and not self.interrupted:
            attempt += 1

            try:
                # Refresh upload record from database to get latest resume state
                upload_record = self.db.get_upload(file_path)

                # Check if we can resume
                existing_session_uri = upload_record.get('upload_session_uri')
                bytes_uploaded = upload_record.get('bytes_uploaded', 0)

                # Mark as uploading
                self.db.mark_uploading(file_path, existing_session_uri)

                # Progress callback to update database
                def progress_callback(current_bytes, total_bytes):
                    if self.interrupted:
                        raise KeyboardInterrupt("Upload interrupted by user")

                    # Update database every ~10MB
                    if current_bytes % (10 * 1024 * 1024) < (1 * 1024 * 1024):
                        self.db.update_progress(file_path, current_bytes)

                # Upload
                print(f"\nAttempt {attempt}/{max_attempts}")
                video_id = self.uploader.upload_video(
                    file_path,
                    title=title,
                    description=description,
                    privacy_status='private',
                    existing_session_uri=existing_session_uri,
                    bytes_uploaded=bytes_uploaded,
                    progress_callback=progress_callback
                )

                if video_id:
                    # Mark as completed
                    self.db.mark_completed(file_path, video_id)
                    print(f"\n✓ Upload completed successfully!")
                    print(f"  Video URL: https://www.youtube.com/watch?v={video_id}")
                    return True
                else:
                    raise Exception("Upload returned no video ID")

            except KeyboardInterrupt as e:
                # Check if this was a forced termination
                if "Forced termination" in str(e):
                    # Re-raise to propagate forced quit
                    raise
                print("\n\nUpload interrupted! Progress has been saved.")
                return False

            except Exception as e:
                error_msg = str(e)
                print(f"\n✗ Upload failed: {error_msg}")

                if attempt < max_attempts:
                    print(f"Retrying... (attempt {attempt + 1}/{max_attempts})")
                    # Clear session URI in database to restart upload fresh
                    self.db.add_or_update_upload(
                        file_path,
                        upload_session_uri=None,
                        bytes_uploaded=0
                    )
                else:
                    # Mark as failed
                    self.db.mark_failed(file_path, error_msg)
                    print(f"\n✗ Upload failed after {max_attempts} attempts")
                    print("  Marked as failed. Fix the issue and run again to retry.")
                    return False

        return False

    def run(self):
        """Run the upload process."""
        print("\n" + "="*60)
        print("YouTube Uploader for DJI Drone Videos")
        print("="*60)
        print(f"Directory: {self.directory}")
        if self.rate_limit_mb:
            print(f"Rate limit: {self.rate_limit_mb} MB/s")
        else:
            print("Rate limit: Unlimited (maximum speed)")
        print(f"Database: {self.db_path}")
        print("="*60 + "\n")

        # Authenticate with YouTube
        print("Authenticating with YouTube...")
        self.uploader.authenticate()
        print("✓ Authentication successful\n")

        # Scan and register videos
        self.scan_and_register_videos()

        # Get pending uploads
        pending_uploads = self.db.get_pending_uploads()

        if not pending_uploads:
            print("\nNo videos to upload. All videos are either completed or failed.")
            print_stats(self.db.get_stats())
            return

        print(f"\n{len(pending_uploads)} video(s) to upload")

        # Process each video
        for upload_record in pending_uploads:
            if self.interrupted:
                break

            file_path = upload_record['file_path']

            # Check if file exists
            if not os.path.exists(file_path):
                print(f"\n✗ File not found: {file_path}")
                self.db.mark_failed(file_path, "File not found", increment_retry=False)
                continue

            # Process video
            success = self.process_video(file_path, upload_record)

            if not success and self.interrupted:
                break

        # Print final statistics
        print("\n" + "="*60)
        if self.interrupted:
            print("Upload session interrupted (graceful shutdown)")
        else:
            print("Upload session completed")
        print("="*60)
        print_stats(self.db.get_stats())

        if self.interrupted:
            print("\nThe current upload was finished before stopping.")
            print("Run the script again to continue with remaining videos.")


def list_videos(args):
    """List all videos with their upload status."""
    # Determine database path - if using default, place it in the video directory
    db_path = args.database
    if args.database == 'upload_state.db':
        db_path = os.path.join(args.directory, 'upload_state.db')

    # Initialize database
    db = UploadDatabase(db_path)

    # Get all uploads
    uploads = db.get_all_uploads()

    if not uploads:
        print("No videos found in database.")
        print(f"\nRun 'upload' command to scan and register videos from {args.directory}")
        return

    # Print header
    print("\n" + "="*100)
    print("Video Upload Status")
    print("="*100)
    print(f"{'Filename':<50} {'Status':<12} {'Progress':<15} {'YouTube ID':<20}")
    print("-"*100)

    # Print each video
    for upload in uploads:
        filename = Path(upload['file_path']).name
        status = upload['status']

        # Format filename (truncate if too long)
        if len(filename) > 47:
            filename = filename[:44] + "..."

        # Format progress
        if upload['bytes_uploaded'] and upload['file_size']:
            progress_pct = (upload['bytes_uploaded'] / upload['file_size']) * 100
            progress = f"{progress_pct:.1f}%"
        else:
            progress = "-"

        # Format YouTube ID
        video_id = upload['youtube_video_id'] or "-"

        # Color coding for status
        status_display = status.upper()
        if status == 'completed':
            status_display = f"✓ {status_display}"
        elif status == 'failed':
            status_display = f"✗ {status_display}"
        elif status == 'uploading':
            status_display = f"⟳ {status_display}"

        print(f"{filename:<50} {status_display:<12} {progress:<15} {video_id:<20}")

    print("-"*100)

    # Print statistics
    stats = db.get_stats()
    print(f"\nTotal: {len(uploads)} | Completed: {stats['completed']} | "
          f"Pending: {stats['pending']} | Uploading: {stats['uploading']} | "
          f"Failed: {stats['failed']}")
    print("="*100 + "\n")

    db.close()


def upload_videos(args):
    """Upload videos to YouTube."""
    # Validate arguments
    if not os.path.exists(args.directory):
        print(f"Error: Directory not found: {args.directory}")
        sys.exit(1)

    if not args.use_1password and not os.path.exists(args.credentials):
        print(f"Error: Credentials file not found: {args.credentials}")
        print("\nPlease either:")
        print("1. Use --use-1password to fetch credentials from 1Password")
        print("2. Or create OAuth credentials file:")
        print("   a. Go to https://console.cloud.google.com/")
        print("   b. Create a project and enable YouTube Data API v3")
        print("   c. Create OAuth 2.0 credentials (Desktop app)")
        print("   d. Download as client_secrets.json")
        sys.exit(1)

    if args.rate_limit is not None and args.rate_limit <= 0:
        print("Error: Rate limit must be positive")
        sys.exit(1)

    # Determine database path - if using default, place it in the video directory
    db_path = args.database
    if args.database == 'upload_state.db':
        db_path = os.path.join(args.directory, 'upload_state.db')

    # Create upload manager and run
    manager = UploadManager(
        directory=args.directory,
        credentials_path=args.credentials,
        rate_limit_mb=args.rate_limit,
        db_path=db_path,
        use_1password=args.use_1password,
        onepassword_item=args.onepassword_item
    )

    try:
        manager.run()
    except KeyboardInterrupt:
        # Forced quit - progress already saved
        sys.exit(0)
    except Exception as e:
        print(f"\nFatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Upload DJI drone videos to YouTube with rate limiting and metadata',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Commands:
  upload    Upload videos to YouTube
  list      List all videos with their upload status

Examples:
  # Upload videos at maximum speed (no rate limit)
  %(prog)s upload

  # Upload videos from current directory at 1 MB/s
  %(prog)s upload --rate-limit 1.0

  # Upload from specific directory at 0.5 MB/s
  %(prog)s upload --directory /path/to/videos --rate-limit 0.5

  # List all videos and their status
  %(prog)s list

  # List videos from specific directory
  %(prog)s list --directory /path/to/videos
        """
    )

    # Add subparsers for commands
    subparsers = parser.add_subparsers(dest='command', help='Command to execute')

    # Upload command
    upload_parser = subparsers.add_parser(
        'upload',
        help='Upload videos to YouTube',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    upload_parser.add_argument(
        '--rate-limit',
        type=float,
        default=None,
        help='Upload rate limit in MB/s (e.g., 1.0, 0.5, 0.2). If not specified, upload at maximum speed.'
    )

    upload_parser.add_argument(
        '--directory',
        type=str,
        default='.',
        help='Directory containing MP4 files (default: current directory)'
    )

    upload_parser.add_argument(
        '--credentials',
        type=str,
        default='client_secrets.json',
        help='Path to YouTube OAuth credentials file (default: client_secrets.json)'
    )

    upload_parser.add_argument(
        '--database',
        type=str,
        default='upload_state.db',
        help='Path to SQLite database (default: upload_state.db)'
    )

    upload_parser.add_argument(
        '--use-1password',
        action='store_true',
        help='Fetch OAuth credentials from 1Password instead of local file'
    )

    upload_parser.add_argument(
        '--onepassword-item',
        '--1password-item',
        type=str,
        default=None,
        dest='onepassword_item',
        help='Name of 1Password item containing credentials (default: youtube-uploader-oauth-client-secret)'
    )

    # List command
    list_parser = subparsers.add_parser(
        'list',
        help='List all videos with their upload status',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    list_parser.add_argument(
        '--directory',
        type=str,
        default='.',
        help='Directory containing MP4 files (default: current directory)'
    )

    list_parser.add_argument(
        '--database',
        type=str,
        default='upload_state.db',
        help='Path to SQLite database (default: upload_state.db)'
    )

    # Parse arguments
    args = parser.parse_args()

    # If no command specified, show help
    if not args.command:
        parser.print_help()
        sys.exit(0)

    # Execute command
    if args.command == 'upload':
        upload_videos(args)
    elif args.command == 'list':
        list_videos(args)


if __name__ == '__main__':
    main()
