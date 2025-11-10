# YouTube Uploader for DJI Drone Videos

Automatically upload DJI drone videos to YouTube with intelligent features:
- **Rate-limited uploads** - Control bandwidth usage
- **Resumable uploads** - Continue after interruptions
- **GPS extraction** - From MP4 metadata or SRT files
- **Location tagging** - Automatic reverse geocoding
- **Progress tracking** - SQLite database tracks all uploads
- **Retry logic** - Automatic retry with fallback

## Quick Start

```bash
# 1. Install system dependencies
brew install exiftool ffmpeg
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Set up Python environment (uv reads version from .python-version)
uv venv
source .venv/bin/activate
uv pip install -e .

# 3. Set up YouTube OAuth (see Setup section below)
# Download client_secrets.json from Google Cloud Console

# 4. Run the uploader (at maximum speed)
python youtube_uploader.py upload

# Or with rate limiting
python youtube_uploader.py upload --rate-limit 1.0
```

## Features

### Core Functionality
- Uploads all MP4 files from a directory to YouTube
- Videos are uploaded as **private** by default
- Tracks upload progress in SQLite database
- **Graceful shutdown support**:
  - Single Ctrl+C: Finishes current upload, then exits cleanly
  - Double Ctrl+C (within 2 seconds): Force quit immediately
  - Progress is always saved and can be resumed later
- Automatic retry on failures (up to 2 attempts)

### Metadata Extraction
- Extracts GPS coordinates from:
  1. DJI SRT telemetry files (if available)
  2. MP4 file XMP metadata (via exiftool)
  3. MP4 ISO 6709 location tags (via ffprobe)
- Converts GPS coordinates to location names (city, country)
- Extracts video technical details (duration, resolution, FPS, file size)

### Video Title & Description
- **Title format**: `DJI_20240101_120000_001 - [City, Country]`
  - Falls back to filename if no location found
- **Description includes**:
  - Location name and GPS coordinates
  - Recording date/time
  - Duration, resolution, frame rate
  - File size and altitude (if available)

### Rate Limiting
- Token Bucket algorithm for smooth bandwidth throttling
- Configurable rate in MB/s (supports fractions like 0.2 for 200 KB/s)
- Prevents network congestion during long uploads

## Requirements

### System Dependencies
- **macOS** (or Linux with modifications)
- **Python 3.8+**
- **ffmpeg/ffprobe** (already present in your system)
- **exiftool** - for GPS extraction from MP4 files
- **uv** - Fast Python package installer (recommended)

### Install System Dependencies
```bash
# Install exiftool via Homebrew
brew install exiftool ffmpeg

# Install uv (modern Python package installer)
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Python Environment Setup

This project uses `uv` for fast dependency management and virtual environment creation.

```bash
# Create virtual environment (reads Python version from .python-version file)
uv venv

# Activate virtual environment
source .venv/bin/activate  # On macOS/Linux
# or
.venv\Scripts\activate  # On Windows

# Install project and dependencies from pyproject.toml
uv pip install -e .
```

**Notes:**
- The `.python-version` file specifies Python 3.11 as the target version
- `uv venv` automatically uses this version if available on your system
- To use a different Python version: `uv venv --python 3.10`
- The virtual environment (`.venv/`) is automatically excluded from git via `.gitignore`
- Dependencies are managed in `pyproject.toml` (no need for separate `requirements.txt`)

## Setup

### Option 1: Using 1Password (Recommended for Security)

If you use 1Password, you can securely store your OAuth credentials and fetch them at runtime without keeping sensitive files in your project directory.

#### Prerequisites
1. Install 1Password CLI:
   ```bash
   brew install 1password-cli
   ```

2. Sign in to 1Password CLI:
   ```bash
   op signin
   ```

#### Store Credentials in 1Password

1. First, create your OAuth credentials following the steps in "Option 2" below
2. Once you have the `client_secrets.json` content, store it in 1Password:
   - Open 1Password
   - Create a new **Secure Note** in your Private vault
   - Name it: `youtube-uploader-oauth-client-secret`
   - Paste the entire contents of `client_secrets.json` into the note
   - Save the item

#### Usage with 1Password

Simply add the `--use-1password` flag when running the uploader:

```bash
# Upload with 1Password credentials
python youtube_uploader.py upload --use-1password

# With rate limiting
python youtube_uploader.py upload --use-1password --rate-limit 1.0

# Use a custom 1Password item name
python youtube_uploader.py upload --use-1password --onepassword-item "my-custom-item-name"
```

The script will:
1. Fetch credentials from 1Password at runtime
2. Store them in a temporary file with restricted permissions (0600)
3. Clean up the temporary file after authentication
4. Save the OAuth token to `token.json` for future use (only needs 1Password on first run)

**Benefits:**
- Credentials never stored in project directory
- No risk of accidentally committing secrets
- Automatic fallback to local file if 1Password unavailable
- OAuth token persists, so 1Password only needed on first run or token refresh

### Option 2: Local Credentials File (Traditional Method)

#### 1. Create Google Cloud Project and OAuth Credentials

##### Step 1: Create Google Cloud Project
1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select an existing one
3. Note your project name

##### Step 2: Enable YouTube Data API v3
1. In the Cloud Console, go to **APIs & Services** > **Library**
2. Search for "YouTube Data API v3"
3. Click **Enable**

##### Step 3: Create OAuth 2.0 Credentials
1. Go to **APIs & Services** > **Credentials**
2. Click **+ CREATE CREDENTIALS** > **OAuth client ID**
3. If prompted, configure the OAuth consent screen:
   - User Type: **External**
   - App name: "DJI YouTube Uploader" (or your choice)
   - User support email: Your email
   - Developer contact: Your email
   - Scopes: Add `.../auth/youtube.upload`
   - Test users: Add your Google account email
4. Back in credentials, click **+ CREATE CREDENTIALS** > **OAuth client ID**
5. Application type: **Desktop app**
6. Name: "DJI YouTube Uploader"
7. Click **Create**
8. Download the credentials JSON file
9. Save it as `client_secrets.json` in the project directory

#### 2. First Run - Authentication
On first run, the script will:
1. Open your default web browser
2. Ask you to log in to your Google account
3. Request permission to upload videos to YouTube
4. Save authentication token to `token.json` for future use

The token is saved locally and the script won't ask for authentication again unless the token expires.

## Usage

The script has two commands: `upload` and `list`.

### Show Help
Display usage information:
```bash
python youtube_uploader.py
# or
python youtube_uploader.py --help
```

### Upload Command

Upload all MP4 files at maximum speed (no rate limit):
```bash
# Make sure virtual environment is activated
source .venv/bin/activate

python youtube_uploader.py upload
```

Upload with rate limiting:
```bash
python youtube_uploader.py upload --rate-limit 1.0
```

Upload from a specific directory:
```bash
python youtube_uploader.py upload --directory /path/to/videos --rate-limit 0.5
```

Use custom credentials:
```bash
python youtube_uploader.py upload --credentials /path/to/client_secrets.json
```

Custom database path:
```bash
python youtube_uploader.py upload --database /path/to/upload_state.db
```

**Rate limit examples:**
```bash
# Maximum speed (no limit)
python youtube_uploader.py upload

# Fast: 2 MB/s
python youtube_uploader.py upload --rate-limit 2.0

# Medium: 1 MB/s
python youtube_uploader.py upload --rate-limit 1.0

# Slow: 0.5 MB/s (500 KB/s)
python youtube_uploader.py upload --rate-limit 0.5

# Very slow: 0.2 MB/s (200 KB/s)
python youtube_uploader.py upload --rate-limit 0.2
```

### List Command

List all videos and their upload status:
```bash
python youtube_uploader.py list
```

List videos from a specific directory:
```bash
python youtube_uploader.py list --directory /path/to/videos
```

List with custom database:
```bash
python youtube_uploader.py list --database /path/to/upload_state.db
```

**Example output:**
```
====================================================================================================
Video Upload Status
====================================================================================================
Filename                                           Status       Progress        YouTube ID
----------------------------------------------------------------------------------------------------
DJI_20240413_123456_001_D.MP4                      ✓ COMPLETED  100.0%          dQw4w9WgXcQ
DJI_20240413_123457_002_D.MP4                      ⟳ UPLOADING  45.2%           -
DJI_20240413_123458_003_D.MP4                      PENDING      -               -
DJI_20240413_123459_004_D.MP4                      ✗ FAILED     23.1%           -
----------------------------------------------------------------------------------------------------

Total: 4 | Completed: 1 | Pending: 1 | Uploading: 1 | Failed: 1
====================================================================================================
```

## Command-Line Arguments

### Upload Command
```
--rate-limit RATE       Upload rate limit in MB/s (optional)
                        Supports fractions like 0.2 for 200 KB/s
                        If not specified, uploads at maximum speed

--directory DIR         Directory containing MP4 files
                        Default: current directory

--credentials FILE      Path to OAuth credentials JSON
                        Default: client_secrets.json
                        (ignored if --use-1password is specified)

--database FILE         Path to SQLite database for tracking
                        Default: upload_state.db

--use-1password         Fetch OAuth credentials from 1Password
                        instead of local file

--onepassword-item NAME Name of 1Password item containing credentials
                        Default: youtube-uploader-oauth-client-secret
```

### List Command
```
--directory DIR      Directory containing MP4 files
                     Default: current directory

--database FILE      Path to SQLite database for tracking
                     Default: upload_state.db
```

## How It Works

### Upload Process
1. **Scan**: Find all MP4 files in directory
2. **Register**: Add new files to database with 'pending' status
3. **For each video**:
   - Extract video metadata (duration, resolution, etc.)
   - Extract GPS from SRT file or MP4 metadata
   - Reverse geocode GPS to location name (only when ready to upload)
   - Format title and description
   - Upload to YouTube with rate limiting
   - Update database with progress after each chunk
   - Mark as completed or failed

### Interrupting and Resuming Uploads
- Upload progress is saved after each 1MB chunk
- **Graceful shutdown** (single Ctrl+C):
  - Finishes uploading the current video (may take a few minutes)
  - Saves progress to database
  - Exits cleanly without starting next video
  - Shows message: "Upload interrupted! Progress has been saved."
- **Force quit** (double Ctrl+C within 2 seconds):
  - Immediately terminates the script
  - Current upload progress is saved up to last chunk
  - Next run will resume from last saved position
  - Shows message: "Force quit! Upload progress has been saved."
- **Network failure or crash**:
  - Database stores current position
  - Next run resumes from last saved position
  - No wasted bandwidth re-uploading completed parts

### Retry Logic
- If upload fails, script automatically retries
- First attempt: Try to resume from last position
- Second attempt: Restart upload from beginning
- After 2 failures: Mark as failed and continue with next video
- Failed videos can be retried on next run

### Status Tracking
Videos can have these statuses in the database:
- **pending**: Not yet uploaded
- **uploading**: Currently being uploaded
- **completed**: Successfully uploaded to YouTube
- **failed**: Upload failed after retries

## File Structure

```
.
├── youtube_uploader.py          # Main script
├── pyproject.toml               # Project config & dependencies
├── .python-version              # Python version specification
├── README.md                     # This file
├── .gitignore                   # Git ignore rules
├── client_secrets.json          # OAuth credentials (create this)
├── token.json                   # OAuth token (auto-created)
├── upload_state.db              # SQLite database (auto-created)
│
├── .venv/                       # Virtual environment (auto-created by uv)
│
├── modules/
│   ├── __init__.py
│   ├── database.py              # SQLite state management
│   ├── youtube_api.py           # YouTube API wrapper
│   ├── metadata_extractor.py   # GPS and metadata extraction
│   ├── geocoder.py              # Reverse geocoding
│   ├── rate_limiter.py          # Bandwidth throttling
│   └── utils.py                 # Helper functions
│
└── *.mp4                        # Your video files
```

## Examples

### Example 1: First Upload with 1Password (Maximum Speed)
```bash
$ python youtube_uploader.py upload --use-1password

============================================================
YouTube Uploader for DJI Drone Videos
============================================================
Directory: .
Rate limit: Unlimited (maximum speed)
Database: upload_state.db
============================================================

Authenticating with YouTube...
✓ Credentials fetched from 1Password (item: youtube-uploader-oauth-client-secret)
[Browser opens for OAuth authentication]
✓ Authentication successful

[... continues with normal upload ...]
```

### Example 2: First Upload (Maximum Speed, Local Credentials)
```bash
$ python youtube_uploader.py upload

============================================================
YouTube Uploader for DJI Drone Videos
============================================================
Directory: /Users/maug/Downloads/a
Rate limit: Unlimited (maximum speed)
Database: upload_state.db
============================================================

Authenticating with YouTube...
[Browser opens for OAuth authentication]
✓ Authentication successful

Scanning directory: /Users/maug/Downloads/a
Found 3 MP4 file(s)
  Registered: DJI_20240413_123456_001_D.MP4
  Registered: DJI_20240413_123457_002_D.MP4
  Registered: DJI_20240413_123458_003_D.MP4

3 video(s) to upload

============================================================
Processing: DJI_20240413_123456_001_D.MP4
============================================================
Extracting video metadata...
Extracting GPS coordinates...
GPS found: 40.712776, -74.005974
Looking up location name...
Location: New York, United States

Title: DJI_20240413_123456_001_D - [New York, United States]
Description:
Location: New York, United States
GPS Coordinates: 40.712776, -74.005974
Altitude: 150.5m

Recorded: 2024-04-13 12:34:56 UTC
Duration: 5m 23s
Resolution: 3840x2160
Frame Rate: 29.97 fps
File Size: 1.23 GB

Attempt 1/2
Uploading DJI_20240413_123456_001_D.MP4: 100%|████████| 1.23GB/1.23GB [20:30<00:00, 1.00MB/s]

✓ Upload completed successfully!
  Video URL: https://www.youtube.com/watch?v=dQw4w9WgXcQ

[... continues with remaining videos ...]
```

### Example 3: Graceful Shutdown (Single Ctrl+C)
```bash
$ python youtube_uploader.py upload --rate-limit 1.0

[... uploading first video ...]
Uploading: 45%|██████████          | 567MB/1.23GB [09:27<10:03, 1.00MB/s]
^C

Interrupt received. Finishing current upload...
(Press Ctrl+C again within 2 seconds to force quit)

[... continues uploading current video ...]
Uploading: 100%|████████████████████| 1.23GB/1.23GB [10:33<00:00, 1.00MB/s]

Upload interrupted! Progress has been saved.

✓ Upload completed successfully!
  Video URL: https://www.youtube.com/watch?v=dQw4w9WgXcQ

============================================================
Upload session interrupted (graceful shutdown)
============================================================
Total: 3 | Completed: 1 | Pending: 2 | Uploading: 0 | Failed: 0

The current upload was finished before stopping.
Run the script again to continue with remaining videos.
```

### Example 4: Force Quit (Double Ctrl+C)
```bash
$ python youtube_uploader.py upload --rate-limit 1.0

[... uploading ...]
Uploading: 45%|██████████          | 567MB/1.23GB [09:27<10:03, 1.00MB/s]
^C

Interrupt received. Finishing current upload...
(Press Ctrl+C again within 2 seconds to force quit)
^C

Force quit! Upload progress has been saved.
Run the script again to resume from where you left off.

$ python youtube_uploader.py upload --rate-limit 1.0

[... resumes from last position ...]
Processing: DJI_20240413_123456_001_D.MP4
Resuming upload from 594,542,592 bytes...
Uploading: 100%|████████████████████| 1.23GB/1.23GB [10:33<00:00, 1.00MB/s]
```

### Example 5: List Videos
```bash
$ python youtube_uploader.py list

====================================================================================================
Video Upload Status
====================================================================================================
Filename                                           Status       Progress        YouTube ID
----------------------------------------------------------------------------------------------------
DJI_20240413_123456_001_D.MP4                      ✓ COMPLETED  100.0%          dQw4w9WgXcQ
DJI_20240413_123457_002_D.MP4                      ✓ COMPLETED  100.0%          xvFZjo5PgG0
DJI_20240413_123458_003_D.MP4                      PENDING      -               -
----------------------------------------------------------------------------------------------------

Total: 3 | Completed: 2 | Pending: 1 | Uploading: 0 | Failed: 0
====================================================================================================
```

## Troubleshooting

### "Credentials file not found"
Make sure `client_secrets.json` is in the same directory as the script, or use `--credentials` to specify the path.

### "PyExifTool not available"
The script will still work but may not extract GPS from all video formats. PyExifTool should be installed automatically with `uv pip install -e .`, but if needed:
```bash
uv pip install PyExifTool
```

### "exiftool command not found"
Install exiftool:
```bash
brew install exiftool
```

### "Geocoding timeout"
Nominatim has a 1 request/second rate limit. The script automatically handles this, but if you see repeated timeouts, your network may be slow or Nominatim may be overloaded. The script will retry automatically.

### "Upload failed after 2 attempts"
Check your internet connection and YouTube API quotas:
- Default quota: 10,000 units/day
- Each upload costs ~1,600 units
- Can upload ~6 videos/day with default quota
- Request quota increase in Google Cloud Console if needed

### Videos are not showing location
Some DJI videos don't have GPS embedded. Make sure:
1. GPS was enabled on the drone during recording
2. The corresponding SRT file is in the same directory
3. exiftool is installed for MP4 GPS extraction

## Database Management

### View Upload Status
You can query the SQLite database directly:
```bash
sqlite3 upload_state.db "SELECT file_path, status, youtube_video_id FROM uploads;"
```

### Reset Failed Uploads
To retry failed uploads:
```bash
sqlite3 upload_state.db "UPDATE uploads SET status='pending', retry_count=0 WHERE status='failed';"
```

### Clear All Upload History
```bash
rm upload_state.db
```
The script will create a fresh database on next run.

## Privacy & Security

- Videos are uploaded as **private** by default
- OAuth token is stored locally in `token.json`
- Never commit `client_secrets.json` or `token.json` to version control
- The `.gitignore` file excludes these files automatically
- **Recommended**: Use `--use-1password` to fetch credentials from 1Password for enhanced security
  - Credentials never stored in project directory
  - Temporary files use restricted permissions (0600)
  - Automatic cleanup after authentication

## Limitations

- Only uploads MP4 files
- Videos must be in the same directory (no recursive scanning)
- Nominatim rate limit: 1 request/second (built into script)
- YouTube API quota: ~6 videos/day with default quota

## License

This script is provided as-is for personal use.

## Support

For issues or questions:
1. Check the troubleshooting section above
2. Review the YouTube Data API documentation
3. Check Google Cloud Console for API quota and errors
