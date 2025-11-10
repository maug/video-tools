"""
SQLite database module for tracking upload state.
"""
import sqlite3
from datetime import datetime
from typing import Optional, Dict, List, Any
import json


class UploadDatabase:
    """Manages SQLite database for upload state tracking."""

    def __init__(self, db_path: str = 'upload_state.db'):
        """
        Initialize database connection.

        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path
        self.conn = None
        self._init_database()

    def _init_database(self):
        """Create database tables if they don't exist."""
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row  # Access columns by name
        cursor = self.conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS uploads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_path TEXT UNIQUE NOT NULL,
                file_size INTEGER,
                file_hash TEXT,

                -- Upload state
                status TEXT DEFAULT 'pending',
                youtube_video_id TEXT,
                upload_session_uri TEXT,
                bytes_uploaded INTEGER DEFAULT 0,

                -- Video metadata
                title TEXT,
                description TEXT,
                tags TEXT,
                category_id INTEGER,
                privacy_status TEXT DEFAULT 'private',

                -- Geolocation
                latitude REAL,
                longitude REAL,
                altitude REAL,
                location_name TEXT,

                -- Timestamps
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                started_at TIMESTAMP,
                completed_at TIMESTAMP,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                -- Error tracking
                error_message TEXT,
                retry_count INTEGER DEFAULT 0
            )
        ''')

        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_status ON uploads(status)
        ''')

        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_file_path ON uploads(file_path)
        ''')

        self.conn.commit()

    def add_or_update_upload(self, file_path: str, **kwargs) -> int:
        """
        Add new upload or update existing one.

        Args:
            file_path: Path to video file
            **kwargs: Additional fields to set

        Returns:
            Row ID
        """
        cursor = self.conn.cursor()

        # Build dynamic SQL for update/insert
        fields = ['file_path', 'last_updated']
        values = [file_path, datetime.now()]
        placeholders = ['?', '?']

        for key, value in kwargs.items():
            fields.append(key)
            values.append(value)
            placeholders.append('?')

        # Check if exists
        cursor.execute('SELECT id FROM uploads WHERE file_path = ?', (file_path,))
        existing = cursor.fetchone()

        if existing:
            # Update existing
            update_fields = [f"{k} = ?" for k in fields[1:]]  # Skip file_path
            sql = f"UPDATE uploads SET {', '.join(update_fields)} WHERE file_path = ?"
            cursor.execute(sql, values[1:] + [file_path])
            row_id = existing[0]
        else:
            # Insert new
            sql = f"INSERT INTO uploads ({', '.join(fields)}) VALUES ({', '.join(placeholders)})"
            cursor.execute(sql, values)
            row_id = cursor.lastrowid

        self.conn.commit()
        return row_id

    def get_upload(self, file_path: str) -> Optional[Dict[str, Any]]:
        """
        Get upload record by file path.

        Args:
            file_path: Path to video file

        Returns:
            Dictionary of upload data or None
        """
        cursor = self.conn.cursor()
        cursor.execute('SELECT * FROM uploads WHERE file_path = ?', (file_path,))
        row = cursor.fetchone()

        if row:
            return dict(row)
        return None

    def get_pending_uploads(self) -> List[Dict[str, Any]]:
        """
        Get all pending uploads.

        Returns:
            List of upload dictionaries
        """
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT * FROM uploads
            WHERE status IN ('pending', 'uploading', 'failed')
            ORDER BY created_at
        ''')
        return [dict(row) for row in cursor.fetchall()]

    def get_all_uploads(self) -> List[Dict[str, Any]]:
        """
        Get all uploads.

        Returns:
            List of upload dictionaries
        """
        cursor = self.conn.cursor()
        cursor.execute('SELECT * FROM uploads ORDER BY created_at')
        return [dict(row) for row in cursor.fetchall()]

    def mark_uploading(self, file_path: str, upload_session_uri: Optional[str] = None):
        """Mark upload as in progress."""
        update_data = {
            'status': 'uploading',
            'started_at': datetime.now()
        }
        if upload_session_uri:
            update_data['upload_session_uri'] = upload_session_uri

        self.add_or_update_upload(file_path, **update_data)

    def update_progress(self, file_path: str, bytes_uploaded: int,
                       upload_session_uri: Optional[str] = None):
        """Update upload progress."""
        update_data = {
            'bytes_uploaded': bytes_uploaded,
            'status': 'uploading'
        }
        if upload_session_uri:
            update_data['upload_session_uri'] = upload_session_uri

        self.add_or_update_upload(file_path, **update_data)

    def mark_completed(self, file_path: str, youtube_video_id: str):
        """Mark upload as completed."""
        self.add_or_update_upload(
            file_path,
            status='completed',
            youtube_video_id=youtube_video_id,
            completed_at=datetime.now(),
            upload_session_uri=None,  # Clear session URI
            error_message=None  # Clear any previous errors
        )

    def mark_failed(self, file_path: str, error_message: str, increment_retry: bool = True):
        """Mark upload as failed."""
        update_data = {
            'status': 'failed',
            'error_message': error_message,
            'upload_session_uri': None  # Clear session URI on failure
        }

        if increment_retry:
            # Get current retry count
            upload = self.get_upload(file_path)
            if upload:
                update_data['retry_count'] = upload.get('retry_count', 0) + 1

        self.add_or_update_upload(file_path, **update_data)

    def get_stats(self) -> Dict[str, int]:
        """Get upload statistics."""
        cursor = self.conn.cursor()

        stats = {}
        cursor.execute("SELECT COUNT(*) FROM uploads WHERE status = 'completed'")
        stats['completed'] = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM uploads WHERE status = 'pending'")
        stats['pending'] = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM uploads WHERE status = 'uploading'")
        stats['uploading'] = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM uploads WHERE status = 'failed'")
        stats['failed'] = cursor.fetchone()[0]

        return stats

    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()
