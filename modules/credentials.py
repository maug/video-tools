"""
Credentials management with 1Password CLI integration.
"""
import os
import subprocess
import tempfile
import json
from pathlib import Path
from typing import Optional, Tuple


class CredentialsManager:
    """Manages credential retrieval from 1Password or local files."""

    DEFAULT_1PASSWORD_ITEM = "youtube-uploader-oauth-client-secret"

    def __init__(self, use_1password: bool = False,
                 onepassword_item: Optional[str] = None,
                 local_credentials_path: str = "client_secrets.json"):
        """
        Initialize credentials manager.

        Args:
            use_1password: Whether to fetch credentials from 1Password
            onepassword_item: Name of 1Password item (uses default if not specified)
            local_credentials_path: Path to local credentials file (fallback)
        """
        self.use_1password = use_1password
        self.onepassword_item = onepassword_item or self.DEFAULT_1PASSWORD_ITEM
        self.local_credentials_path = local_credentials_path
        self._temp_file = None

    def is_1password_cli_available(self) -> bool:
        """Check if 1Password CLI is installed and accessible."""
        try:
            result = subprocess.run(
                ["op", "--version"],
                capture_output=True,
                text=True,
                timeout=5
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False

    def fetch_from_1password(self, field: str = "notesPlain") -> str:
        """
        Fetch credentials from 1Password.

        Args:
            field: Field to retrieve from 1Password item

        Returns:
            Credentials content as string

        Raises:
            RuntimeError: If 1Password CLI fails or credentials not found
        """
        try:
            # Construct 1Password reference
            # Format: op://vault/item/field
            # We'll use the default Private vault
            op_reference = f"op://Private/{self.onepassword_item}/{field}"

            result = subprocess.run(
                ["op", "read", op_reference],
                capture_output=True,
                text=True,
                timeout=30,
                check=True
            )

            if not result.stdout:
                raise RuntimeError(f"1Password returned empty credentials for {op_reference}")

            # Validate it's valid JSON
            try:
                json.loads(result.stdout)
            except json.JSONDecodeError as e:
                raise RuntimeError(f"Invalid JSON in 1Password item: {e}")

            return result.stdout

        except subprocess.CalledProcessError as e:
            error_msg = e.stderr.strip() if e.stderr else "Unknown error"
            raise RuntimeError(
                f"Failed to fetch credentials from 1Password: {error_msg}\n\n"
                f"Make sure:\n"
                f"1. 1Password CLI is installed: brew install 1password-cli\n"
                f"2. You're signed in: op signin\n"
                f"3. Item '{self.onepassword_item}' exists in your Private vault\n"
                f"4. The item contains your client_secrets.json content"
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError("1Password CLI timed out. Please try again.")

    def get_credentials_path(self) -> str:
        """
        Get path to credentials file.

        If using 1Password, fetches credentials and writes to temporary file.
        Otherwise returns local file path.

        Returns:
            Path to credentials file (may be temporary)

        Raises:
            RuntimeError: If credentials cannot be retrieved
        """
        if self.use_1password:
            # Check if 1Password CLI is available
            if not self.is_1password_cli_available():
                print("Warning: 1Password CLI not available. Falling back to local file.")
                return self._fallback_to_local()

            try:
                # Fetch from 1Password
                credentials_content = self.fetch_from_1password()

                # Write to temporary file with restricted permissions
                self._temp_file = tempfile.NamedTemporaryFile(
                    mode='w',
                    suffix='.json',
                    prefix='youtube_creds_',
                    delete=False
                )
                self._temp_file.write(credentials_content)
                self._temp_file.close()

                # Set restrictive permissions (owner read/write only)
                os.chmod(self._temp_file.name, 0o600)

                print(f"✓ Credentials fetched from 1Password (item: {self.onepassword_item})")
                return self._temp_file.name

            except RuntimeError as e:
                print(f"Error: {e}")
                print("\nFalling back to local file...")
                return self._fallback_to_local()
        else:
            return self._fallback_to_local()

    def _fallback_to_local(self) -> str:
        """Fall back to local credentials file."""
        if not os.path.exists(self.local_credentials_path):
            raise RuntimeError(
                f"Credentials file not found: {self.local_credentials_path}\n\n"
                f"Please either:\n"
                f"1. Create {self.local_credentials_path} with your OAuth credentials\n"
                f"2. Use --use-1password to fetch from 1Password\n\n"
                f"To set up OAuth credentials:\n"
                f"1. Go to https://console.cloud.google.com/\n"
                f"2. Create a project and enable YouTube Data API v3\n"
                f"3. Create OAuth 2.0 credentials (Desktop app)\n"
                f"4. Download as client_secrets.json"
            )

        return self.local_credentials_path

    def cleanup(self):
        """Clean up temporary files."""
        if self._temp_file and os.path.exists(self._temp_file.name):
            try:
                os.unlink(self._temp_file.name)
            except OSError:
                pass  # Best effort cleanup

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - clean up temp files."""
        self.cleanup()
        return False
