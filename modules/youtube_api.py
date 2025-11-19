"""
YouTube API module with resumable upload support and rate limiting.
"""
import os
import time
from typing import Optional, Dict, Any
from pathlib import Path

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from tqdm import tqdm

from modules.rate_limiter import TokenBucket
from modules.credentials import CredentialsManager


class ThrottledMediaFileUpload(MediaFileUpload):
    """MediaFileUpload with bandwidth throttling."""

    def __init__(self, *args, throttler: Optional[TokenBucket] = None,
                 progress_callback=None, **kwargs):
        """
        Initialize throttled media upload.

        Args:
            throttler: TokenBucket rate limiter
            progress_callback: Function to call with progress updates
        """
        super().__init__(*args, **kwargs)
        self.throttler = throttler
        self.progress_callback = progress_callback

    def getbytes(self, begin: int, length: int) -> bytes:
        """
        Override to add throttling and progress tracking.

        Args:
            begin: Start byte position
            length: Number of bytes to read

        Returns:
            Bytes chunk
        """
        # Get chunk from parent
        chunk = super().getbytes(begin, length)

        # Apply throttling
        if self.throttler:
            self.throttler.consume(len(chunk))

        # Report progress
        if self.progress_callback:
            self.progress_callback(begin + len(chunk))

        return chunk


class YouTubeUploader:
    """YouTube API wrapper with resumable uploads and rate limiting."""

    SCOPES = ['https://www.googleapis.com/auth/youtube.upload']
    API_SERVICE_NAME = 'youtube'
    API_VERSION = 'v3'

    def __init__(self, credentials_path: str, token_path: str = 'token.json',
                 rate_limit_mb: Optional[float] = None,
                 use_1password: bool = False,
                 onepassword_item: Optional[str] = None):
        """
        Initialize YouTube uploader.

        Args:
            credentials_path: Path to client_secrets.json (fallback if not using 1Password)
            token_path: Path to store OAuth token
            rate_limit_mb: Rate limit in MB/s (None for unlimited)
            use_1password: Whether to fetch credentials from 1Password
            onepassword_item: Name of 1Password item (uses default if not specified)
        """
        self.credentials_path = credentials_path
        self.token_path = token_path
        self.rate_limit_mb = rate_limit_mb
        self.throttler = TokenBucket(rate_limit_mb) if rate_limit_mb else None
        self.youtube = None

        # Initialize credentials manager
        self.credentials_manager = CredentialsManager(
            use_1password=use_1password,
            onepassword_item=onepassword_item,
            local_credentials_path=credentials_path
        )

    def authenticate(self):
        """Authenticate with YouTube API using OAuth 2.0."""
        creds = None

        # Load existing token
        if os.path.exists(self.token_path):
            try:
                creds = Credentials.from_authorized_user_file(self.token_path, self.SCOPES)
            except Exception as e:
                print(f"Warning: Could not load token: {e}")

        # Refresh or get new credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception as e:
                    print(f"Warning: Token refresh failed: {e}")
                    creds = None

            if not creds:
                # Get credentials path (from 1Password or local file)
                actual_credentials_path = self.credentials_manager.get_credentials_path()

                try:
                    # Start OAuth flow
                    flow = InstalledAppFlow.from_client_secrets_file(
                        actual_credentials_path, self.SCOPES)
                    creds = flow.run_local_server(port=0)
                finally:
                    # Clean up temporary file if using 1Password
                    self.credentials_manager.cleanup()

            # Save credentials
            with open(self.token_path, 'w') as token:
                token.write(creds.to_json())

        self.youtube = build(self.API_SERVICE_NAME, self.API_VERSION, credentials=creds)

    def upload_video(self, file_path: str, title: str, description: str,
                    privacy_status: str = 'private',
                    existing_session_uri: Optional[str] = None,
                    bytes_uploaded: int = 0,
                    progress_callback=None,
                    max_retries: int = 10) -> Optional[str]:
        """
        Upload video with resumable upload support.

        Args:
            file_path: Path to video file
            title: Video title
            description: Video description
            privacy_status: Privacy status (private, unlisted, public)
            existing_session_uri: Resume URI from previous upload attempt
            bytes_uploaded: Bytes already uploaded
            progress_callback: Function to call with (bytes_uploaded, total_bytes)
            max_retries: Maximum retry attempts

        Returns:
            YouTube video ID or None on failure
        """
        if not self.youtube:
            self.authenticate()

        file_size = os.path.getsize(file_path)

        # Prepare video metadata
        body = {
            'snippet': {
                'title': title,
                'description': description,
            },
            'status': {
                'privacyStatus': privacy_status
            }
        }

        # Configure media upload with chunking
        # Use 1MB chunks for better rate limiting control
        chunk_size = 1024 * 1024  # 1MB

        media = ThrottledMediaFileUpload(
            file_path,
            mimetype='video/mp4',
            resumable=True,
            chunksize=chunk_size,
            throttler=self.throttler,
            progress_callback=progress_callback
        )

        # Prepare request
        request = self.youtube.videos().insert(
            part='snippet,status',
            body=body,
            media_body=media
        )

        # Resume from previous session if available
        if existing_session_uri:
            try:
                request.resumable_uri = existing_session_uri
                media.stream().seek(bytes_uploaded)
                print(f"Resuming upload from {bytes_uploaded:,} bytes...")
            except Exception as e:
                print(f"Warning: Could not resume upload: {e}")
                print("Starting fresh upload...")
                existing_session_uri = None

        # Upload with progress tracking
        response = None
        retry_count = 0
        last_progress = 0

        # Progress bar
        pbar = tqdm(
            total=file_size,
            unit='B',
            unit_scale=True,
            desc=f"Uploading {Path(file_path).name}",
            initial=bytes_uploaded
        )

        try:
            while response is None:
                try:
                    status, response = request.next_chunk()

                    if status:
                        current_progress = int(status.resumable_progress)
                        progress_delta = current_progress - last_progress
                        pbar.update(progress_delta)
                        last_progress = current_progress

                        # Apply rate limiting after chunk upload
                        if self.throttler and progress_delta > 0:
                            self.throttler.consume(progress_delta)

                        # Call external progress callback
                        if progress_callback:
                            progress_callback(current_progress, file_size)

                except HttpError as e:
                    if e.resp.status in [500, 502, 503, 504]:
                        # Retry on server errors
                        retry_count += 1
                        if retry_count > max_retries:
                            print(f"\nUpload failed after {max_retries} retries")
                            pbar.close()
                            raise

                        wait_time = min(2 ** retry_count, 60)  # Max 60 seconds
                        print(f"\nServer error {e.resp.status}. Retrying in {wait_time}s... (attempt {retry_count}/{max_retries})")
                        time.sleep(wait_time)
                    else:
                        pbar.close()
                        raise

        finally:
            pbar.close()

        if response and 'id' in response:
            print(f"\nUpload successful! Video ID: {response['id']}")
            return response['id']

        return None

    def delete_video(self, video_id: str) -> bool:
        """
        Delete a video from YouTube.

        Args:
            video_id: YouTube video ID

        Returns:
            True if successful, False otherwise
        """
        if not self.youtube:
            self.authenticate()

        try:
            self.youtube.videos().delete(id=video_id).execute()
            print(f"Deleted video {video_id}")
            return True
        except HttpError as e:
            print(f"Failed to delete video {video_id}: {e}")
            return False

    def get_video_info(self, video_id: str) -> Optional[Dict[str, Any]]:
        """
        Get video information.

        Args:
            video_id: YouTube video ID

        Returns:
            Video information dictionary or None
        """
        if not self.youtube:
            self.authenticate()

        try:
            response = self.youtube.videos().list(
                part='snippet,status,contentDetails',
                id=video_id
            ).execute()

            if response.get('items'):
                return response['items'][0]

        except HttpError as e:
            print(f"Failed to get video info for {video_id}: {e}")

        return None
