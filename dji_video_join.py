#!/usr/bin/env python3

import os
import argparse
import subprocess
import shutil
import time
from datetime import datetime

# ANSI color codes
GREEN = '\033[92m'
RED = '\033[91m'
YELLOW = '\033[93m'
CYAN = '\033[96m'
BLUE = '\033[94m'
MAGENTA = '\033[95m'
RESET = '\033[0m'

def format_size(size):
    """Format bytes to human readable"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size < 1024.0:
            return f"{size:.1f}{unit}"
        size /= 1024.0
    return f"{size:.1f}PB"

def format_elapsed_time(seconds):
    """Format elapsed time in seconds to human readable format"""
    if seconds < 60:
        return f"{seconds:.1f}s"
    elif seconds < 3600:
        mins = int(seconds // 60)
        secs = seconds % 60
        return f"{mins}m {secs:.1f}s"
    else:
        hours = int(seconds // 3600)
        mins = int((seconds % 3600) // 60)
        secs = seconds % 60
        return f"{hours}h {mins}m {secs:.1f}s"

def get_video_duration(filepath):
    """Get video duration in seconds using ffprobe"""
    try:
        result = subprocess.run([
            'ffprobe', '-v', 'error',
            '-show_entries', 'format=duration',
            '-of', 'default=noprint_wrappers=1:nokey=1',
            filepath
        ], capture_output=True, text=True, check=True)
        return float(result.stdout.strip())
    except Exception:
        return 0

def get_video_creation_time(filepath):
    """Get video creation time from metadata using ffprobe"""
    try:
        result = subprocess.run([
            'ffprobe', '-v', 'error',
            '-show_entries', 'format_tags=creation_time',
            '-of', 'default=noprint_wrappers=1:nokey=1',
            filepath
        ], capture_output=True, text=True, check=True)

        creation_str = result.stdout.strip()
        if creation_str:
            # Parse ISO format datetime and convert to naive (remove timezone info)
            dt = datetime.fromisoformat(creation_str.replace('Z', '+00:00'))
            return dt.replace(tzinfo=None)
    except Exception:
        pass

    # Fallback to file modification time (already naive)
    return datetime.fromtimestamp(os.path.getmtime(filepath))

def find_video_groups(directory='.', size_threshold=3.0, time_threshold=60):
    """
    Find groups of video files that are likely parts of one recording.

    Args:
        directory: Directory to scan
        size_threshold: Size in GB - files around this size are considered "split files"
        time_threshold: Max seconds between videos to consider them part of same recording
    """
    mp4_files = []

    # Get all MP4 files with metadata
    for filename in os.listdir(directory):
        if filename.upper().endswith(('.MP4', '.MOV')):
            # Skip already merged files to prevent re-merging
            if '_merged_' in filename:
                continue

            filepath = os.path.join(directory, filename)
            try:
                size = os.path.getsize(filepath)
                creation_time = get_video_creation_time(filepath)
                duration = get_video_duration(filepath)

                mp4_files.append({
                    'filename': filename,
                    'filepath': filepath,
                    'size': size,
                    'size_gb': size / (1024**3),
                    'creation_time': creation_time,
                    'duration': duration
                })
            except Exception as e:
                print(f"{RED}Warning: Could not process {filename}: {e}{RESET}")

    # Sort by creation time
    mp4_files.sort(key=lambda x: x['creation_time'])

    if not mp4_files:
        return []

    print(f"\n{CYAN}Analysis:{RESET}")
    print(f"  Found {len(mp4_files)} video file(s)")

    # Determine if files look like they're split (many files around same size)
    large_files = [f for f in mp4_files if f['size_gb'] >= size_threshold - 0.5]

    if large_files:
        avg_size = sum(f['size_gb'] for f in large_files) / len(large_files)
        print(f"  {len(large_files)} file(s) around {avg_size:.1f}GB (likely split files)")

    # Group files that are close in time and similar in size
    groups = []
    current_group = []

    for i, video in enumerate(mp4_files):
        if not current_group:
            current_group.append(video)
        else:
            last_video = current_group[-1]

            # Calculate time difference
            time_diff = (video['creation_time'] - last_video['creation_time']).total_seconds()

            # Estimate expected time based on last video's duration
            expected_time = last_video['duration'] if last_video['duration'] > 0 else 0

            # Check if videos should be grouped:
            # Time difference is reasonable (within threshold or close to video duration)
            time_matches = (
                time_diff <= time_threshold or
                (expected_time > 0 and abs(time_diff - expected_time) <= 30)
            )

            # Check size criteria
            is_large_file = video['size_gb'] >= size_threshold - 0.5
            last_is_large = last_video['size_gb'] >= size_threshold - 0.5

            # Determine if this video should be added to current group:
            # 1. Both are large files and time matches (normal split continuation)
            # 2. Last was large, current is smaller, and time matches (final part of split)
            should_group = False
            if is_large_file and last_is_large and time_matches:
                # Both large, normal continuation
                should_group = True
            elif last_is_large and not is_large_file and time_matches and len(current_group) >= 1:
                # Last was large, this is smaller - likely final part
                should_group = True

            if should_group:
                current_group.append(video)
            else:
                # Save current group if it has multiple parts
                if len(current_group) > 1:
                    groups.append(current_group)
                current_group = [video]

    # Don't forget the last group
    if len(current_group) > 1:
        groups.append(current_group)

    return groups

def create_output_filename(first_video, output_dir='.'):
    """Create output filename based on first video's creation time"""
    dt = first_video['creation_time']

    # Extract base name without extension
    base_name = os.path.splitext(first_video['filename'])[0]

    # Create filename: BASENAME_merged_YYYYMMDD_HHMMSS.MP4
    output_name = f"{base_name}_merged_{dt.strftime('%Y%m%d_%H%M%S')}.MP4"
    return os.path.join(output_dir, output_name)

def move_video_group(group, dest_dir, group_num=None, total_groups=None):
    """Move all videos and SRT files in a group to destination directory"""

    group_label = f"Group {group_num}/{total_groups}" if group_num and total_groups else "group"
    print(f"\n{BLUE}Moving {group_label}:{RESET}")
    total_size = sum(v['size'] for v in group)
    total_duration = sum(v['duration'] for v in group)

    print(f"  Parts: {len(group)}")
    print(f"  Total size: {format_size(total_size)}")
    print(f"  Total duration: {total_duration:.1f}s ({total_duration/60:.1f}min)")
    print(f"  Time span: {group[0]['creation_time'].strftime('%Y-%m-%d %H:%M:%S')} to {group[-1]['creation_time'].strftime('%H:%M:%S')}")
    print(f"  Destination: {CYAN}{dest_dir}{RESET}")

    for i, video in enumerate(group, 1):
        time_str = video['creation_time'].strftime('%H:%M:%S')
        print(f"    {i}. {video['filename']}")
        print(f"       {format_size(video['size'])}, {video['duration']:.1f}s, {time_str}")

    # Move all files in the group
    moved_count = 0
    for video in group:
        try:
            # Move video file
            dest_path = os.path.join(dest_dir, video['filename'])
            shutil.move(video['filepath'], dest_path)
            print(f"  {GREEN}✓ Moved:{RESET} {video['filename']}")
            moved_count += 1

            # Check for and move SRT file
            srt_path = os.path.splitext(video['filepath'])[0] + '.SRT'
            if not os.path.exists(srt_path):
                srt_path = os.path.splitext(video['filepath'])[0] + '.srt'

            if os.path.exists(srt_path):
                srt_filename = os.path.basename(srt_path)
                dest_srt_path = os.path.join(dest_dir, srt_filename)
                shutil.move(srt_path, dest_srt_path)
                print(f"  {GREEN}✓ Moved SRT:{RESET} {srt_filename}")

        except Exception as e:
            print(f"  {RED}✗ Error moving {video['filename']}: {e}{RESET}")

    return moved_count == len(group), moved_count

def delete_video_group(group, interactive=True, dry_run=False):
    """Delete all videos in a group"""

    print(f"\n{BLUE}{'[DRY RUN] ' if dry_run else ''}Deleting group:{RESET}")
    total_size = sum(v['size'] for v in group)
    total_duration = sum(v['duration'] for v in group)

    print(f"  Parts: {len(group)}")
    print(f"  Total size: {format_size(total_size)}")
    print(f"  Total duration: {total_duration:.1f}s ({total_duration/60:.1f}min)")
    print(f"  Time span: {group[0]['creation_time'].strftime('%Y-%m-%d %H:%M:%S')} to {group[-1]['creation_time'].strftime('%H:%M:%S')}")

    for i, video in enumerate(group, 1):
        time_str = video['creation_time'].strftime('%H:%M:%S')
        print(f"    {i}. {video['filename']}")
        print(f"       {format_size(video['size'])}, {video['duration']:.1f}s, {time_str}")

    if dry_run:
        return True, len(group), False

    # Interactive confirmation
    if interactive:
        while True:
            response = input(f"\n{YELLOW}Delete this group? [y]es / [n]o / [a]bort: {RESET}").lower().strip()
            if response in ['y', 'yes']:
                break
            elif response in ['n', 'no']:
                print(f"{YELLOW}Skipping this group.{RESET}")
                return False, 0, False
            elif response in ['a', 'abort']:
                print(f"{RED}Aborting deletion.{RESET}")
                return False, 0, True
            else:
                print(f"{RED}Invalid response. Please enter 'y', 'n', or 'a'.{RESET}")

    # Delete all files in the group
    deleted_count = 0
    for video in group:
        try:
            os.remove(video['filepath'])
            print(f"  {GREEN}✓ Deleted:{RESET} {video['filename']}")
            deleted_count += 1
        except Exception as e:
            print(f"  {RED}✗ Error deleting {video['filename']}: {e}{RESET}")

    return deleted_count == len(group), deleted_count, False

def join_videos(group, output_file, dry_run=False, group_num=None, total_groups=None, delete_after=False):
    """Join videos using ffmpeg concat demuxer"""

    group_label = f"Group {group_num}/{total_groups}" if group_num and total_groups else "group"
    print(f"\n{BLUE}{'[DRY RUN] ' if dry_run else ''}Processing {group_label}:{RESET}")
    total_size = sum(v['size'] for v in group)
    total_duration = sum(v['duration'] for v in group)

    print(f"  Parts: {len(group)}")
    print(f"  Total size: {format_size(total_size)}")
    print(f"  Total duration: {total_duration:.1f}s ({total_duration/60:.1f}min)")
    print(f"  Time span: {group[0]['creation_time'].strftime('%Y-%m-%d %H:%M:%S')} to {group[-1]['creation_time'].strftime('%H:%M:%S')}")
    print(f"  Output: {CYAN}{output_file}{RESET}")

    for i, video in enumerate(group, 1):
        time_str = video['creation_time'].strftime('%H:%M:%S')
        print(f"    {i}. {video['filename']}")
        print(f"       {format_size(video['size'])}, {video['duration']:.1f}s, {time_str}")

    # Check if output already exists and show status
    if os.path.exists(output_file):
        output_size = os.path.getsize(output_file)
        print(f"  {GREEN}✓ Merged output exists:{RESET} {format_size(output_size)}")

    if dry_run:
        return True

    # Check if output file already exists
    if os.path.exists(output_file):
        print(f"{YELLOW}⚠ Output file already exists, skipping:{RESET} {os.path.basename(output_file)}")
        return True

    # Create concat file list
    concat_file = 'concat_list.txt'
    try:
        with open(concat_file, 'w') as f:
            for video in group:
                # Use absolute path to avoid issues
                abs_path = os.path.abspath(video['filepath'])
                # Escape single quotes in path
                escaped_path = abs_path.replace("'", "'\\''")
                f.write(f"file '{escaped_path}'\n")

        # Get creation_time from first video to preserve it
        creation_time = group[0]['creation_time'].strftime('%Y-%m-%dT%H:%M:%S.000000Z')

        # Run ffmpeg
        print(f"\n{YELLOW}Joining videos...{RESET}")
        result = subprocess.run([
            'ffmpeg', '-f', 'concat', '-safe', '0',
            '-i', concat_file,
            '-c', 'copy',  # Copy without re-encoding
            '-metadata', f'creation_time={creation_time}',  # Preserve creation time
            '-y',  # Overwrite output file if exists
            output_file
        ], capture_output=True, text=True)

        if result.returncode == 0:
            # Set file timestamp to match first video
            first_video_stat = os.stat(group[0]['filepath'])
            os.utime(output_file, (first_video_stat.st_atime, first_video_stat.st_mtime))

            output_size = os.path.getsize(output_file)
            output_duration = get_video_duration(output_file)
            print(f"{GREEN}✓ Successfully created:{RESET} {output_file}")
            print(f"  Output size: {format_size(output_size)}")
            print(f"  Output duration: {output_duration:.1f}s ({output_duration/60:.1f}min)")

            # Copy SRT file if it exists for the first video part
            first_video_srt = os.path.splitext(group[0]['filepath'])[0] + '.SRT'
            if not os.path.exists(first_video_srt):
                # Try lowercase extension
                first_video_srt = os.path.splitext(group[0]['filepath'])[0] + '.srt'

            if os.path.exists(first_video_srt):
                output_srt = os.path.splitext(output_file)[0] + '.SRT'
                try:
                    shutil.copy2(first_video_srt, output_srt)
                    print(f"{GREEN}✓ Copied SRT file:{RESET} {os.path.basename(output_srt)}")
                except Exception as e:
                    print(f"{YELLOW}⚠ Could not copy SRT file: {e}{RESET}")

            # Delete partial files if requested
            if delete_after:
                print(f"\n{YELLOW}Deleting partial files...{RESET}")
                deleted_count = 0
                for video in group:
                    try:
                        # Delete video file
                        os.remove(video['filepath'])
                        print(f"  {GREEN}✓ Deleted:{RESET} {video['filename']}")
                        deleted_count += 1

                        # Delete SRT file if it exists
                        srt_path = os.path.splitext(video['filepath'])[0] + '.SRT'
                        if not os.path.exists(srt_path):
                            srt_path = os.path.splitext(video['filepath'])[0] + '.srt'

                        if os.path.exists(srt_path):
                            os.remove(srt_path)
                            print(f"  {GREEN}✓ Deleted SRT:{RESET} {os.path.basename(srt_path)}")

                    except Exception as e:
                        print(f"  {RED}✗ Error deleting {video['filename']}: {e}{RESET}")

                print(f"{GREEN}✓ Deleted {deleted_count}/{len(group)} partial file(s){RESET}")

            return True
        else:
            print(f"{RED}✗ Error joining videos:{RESET}")
            print(result.stderr)
            return False

    finally:
        # Cleanup concat file
        if os.path.exists(concat_file):
            os.remove(concat_file)

def main():
    parser = argparse.ArgumentParser(
        description='Find and join split drone video recordings based on timestamps and file sizes',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s check                           # Check for split videos without processing
  %(prog)s check ./my/videos               # Check in specific directory
  %(prog)s run                             # Process all found videos
  %(prog)s run ./my/videos --max 2         # Process first 2 groups in directory
  %(prog)s run --output-dir ./joined       # Save to specific directory
  %(prog)s run --delete                    # Merge videos and delete partial files
  %(prog)s delete ./my/videos --max 2      # Delete parts of first 2 video groups
  %(prog)s move ./source ./dest            # Move unmerged groups to destination
  %(prog)s move ./source ./dest --max 5    # Move first 5 unmerged groups
  %(prog)s run --size-threshold 3.5        # Consider files ~3.5GB as split files
  %(prog)s check --time-threshold 120      # Allow up to 120s gap between parts
        """
    )

    # Add subcommands
    subparsers = parser.add_subparsers(dest='command', help='Command to execute')

    # Check command
    check_parser = subparsers.add_parser('check', help='Check for split videos without processing')
    check_parser.add_argument('directory', nargs='?', default='.',
                             help='Directory to search for videos (default: current directory)')
    check_parser.add_argument('--size-threshold', type=float, default=3.0, metavar='GB',
                             help='Size threshold in GB for detecting split files (default: 3.0)')
    check_parser.add_argument('--time-threshold', type=int, default=60, metavar='SECONDS',
                             help='Max seconds between videos to group them (default: 60)')

    # Run command
    run_parser = subparsers.add_parser('run', help='Process and join split videos')
    run_parser.add_argument('directory', nargs='?', default='.',
                           help='Directory to search for videos (default: current directory)')
    run_parser.add_argument('--max', type=int, metavar='N',
                           help='Maximum number of video groups to process')
    run_parser.add_argument('--output-dir', default=None,
                           help='Output directory for joined videos (default: source directory)')
    run_parser.add_argument('--delete', action='store_true',
                           help='Delete partial files after successful merge')
    run_parser.add_argument('--size-threshold', type=float, default=3.0, metavar='GB',
                           help='Size threshold in GB for detecting split files (default: 3.0)')
    run_parser.add_argument('--time-threshold', type=int, default=60, metavar='SECONDS',
                           help='Max seconds between videos to group them (default: 60)')

    # Delete command
    delete_parser = subparsers.add_parser('delete', help='Delete parts of split video groups')
    delete_parser.add_argument('directory', nargs='?', default='.',
                              help='Directory to search for videos (default: current directory)')
    delete_parser.add_argument('--max', type=int, metavar='N',
                              help='Maximum number of video groups to delete')
    delete_parser.add_argument('--force', action='store_true',
                              help='Delete without interactive confirmation')
    delete_parser.add_argument('--size-threshold', type=float, default=3.0, metavar='GB',
                              help='Size threshold in GB for detecting split files (default: 3.0)')
    delete_parser.add_argument('--time-threshold', type=int, default=60, metavar='SECONDS',
                              help='Max seconds between videos to group them (default: 60)')

    # Move command
    move_parser = subparsers.add_parser('move', help='Move unmerged video groups to destination directory')
    move_parser.add_argument('source_dir',
                            help='Source directory to search for videos')
    move_parser.add_argument('dest_dir',
                            help='Destination directory to move videos to')
    move_parser.add_argument('--max', type=int, metavar='N',
                            help='Maximum number of video groups to move')
    move_parser.add_argument('--size-threshold', type=float, default=3.0, metavar='GB',
                            help='Size threshold in GB for detecting split files (default: 3.0)')
    move_parser.add_argument('--time-threshold', type=int, default=60, metavar='SECONDS',
                            help='Max seconds between videos to group them (default: 60)')

    args = parser.parse_args()

    # If no command provided, show usage
    if not args.command:
        parser.print_help()
        return

    is_check_mode = args.command == 'check'
    is_delete_mode = args.command == 'delete'
    is_move_mode = args.command == 'move'

    # Get input directory from positional argument
    if is_move_mode:
        input_dir = args.source_dir
        dest_dir = args.dest_dir
        # Create destination directory if needed
        os.makedirs(dest_dir, exist_ok=True)
    else:
        input_dir = args.directory

    # Set output directory to source directory if not specified (only for run mode)
    if args.command == 'run':
        if args.output_dir is None:
            args.output_dir = input_dir
        # Create output directory if needed
        if args.output_dir != '.':
            os.makedirs(args.output_dir, exist_ok=True)

    print(f"{CYAN}Scanning for split videos in: {input_dir}{RESET}")
    print(f"  Size threshold: {args.size_threshold}GB")
    print(f"  Time threshold: {args.time_threshold}s")

    groups = find_video_groups(
        input_dir,
        size_threshold=args.size_threshold,
        time_threshold=args.time_threshold
    )

    if not groups:
        print(f"\n{YELLOW}No split videos found.{RESET}")
        return

    print(f"\n{GREEN}Found {len(groups)} split video group(s){RESET}")

    # For move mode, filter out already merged groups
    if is_move_mode:
        unmerged_groups = []
        for group in groups:
            output_file = create_output_filename(group[0], input_dir)
            if not os.path.exists(output_file):
                unmerged_groups.append(group)

        if len(unmerged_groups) < len(groups):
            merged_count = len(groups) - len(unmerged_groups)
            print(f"{YELLOW}Skipping {merged_count} already merged group(s){RESET}")

        groups = unmerged_groups

        if not groups:
            print(f"\n{YELLOW}No unmerged groups found to move.{RESET}")
            return

        print(f"{GREEN}Found {len(groups)} unmerged group(s) to move{RESET}")

    # Calculate total size across all groups
    total_size_all_groups = sum(sum(v['size'] for v in group) for group in groups)
    total_duration_all_groups = sum(sum(v['duration'] for v in group) for group in groups)
    print(f"{CYAN}Total size of all groups: {format_size(total_size_all_groups)}{RESET}")
    print(f"{CYAN}Total duration of all groups: {total_duration_all_groups:.1f}s ({total_duration_all_groups/60:.1f}min){RESET}\n")

    # Apply max limit if specified (available in run, delete, and move modes)
    groups_to_process = groups[:args.max] if (hasattr(args, 'max') and args.max) else groups

    if hasattr(args, 'max') and args.max and len(groups) > args.max:
        print(f"{YELLOW}Processing only first {args.max} group(s) (out of {len(groups)} found){RESET}\n")

    # Start tracking total time
    total_start_time = time.time()

    # Process groups based on mode
    if is_move_mode:
        # Move mode
        success_count = 0
        total_files_moved = 0

        for idx, group in enumerate(groups_to_process, 1):
            success, files_moved = move_video_group(
                group,
                dest_dir,
                group_num=idx,
                total_groups=len(groups_to_process)
            )
            if success:
                success_count += 1
            total_files_moved += files_moved

        # Summary
        print(f"\n{CYAN}{'='*60}{RESET}")
        total_elapsed = time.time() - total_start_time
        print(f"{MAGENTA}⏱ Total elapsed time: {format_elapsed_time(total_elapsed)}{RESET}")
        print(f"{GREEN}Moved {total_files_moved} file(s) from {success_count}/{len(groups_to_process)} video group(s).{RESET}")
    elif is_delete_mode:
        # Delete mode
        success_count = 0
        total_files_deleted = 0
        interactive = not args.force

        for idx, group in enumerate(groups_to_process, 1):
            success, files_deleted, abort = delete_video_group(
                group,
                interactive=interactive,
                dry_run=False
            )
            if abort:
                print(f"\n{RED}Deletion aborted by user.{RESET}")
                break
            if success:
                success_count += 1
            total_files_deleted += files_deleted

        # Summary
        print(f"\n{CYAN}{'='*60}{RESET}")
        total_elapsed = time.time() - total_start_time
        print(f"{MAGENTA}⏱ Total elapsed time: {format_elapsed_time(total_elapsed)}{RESET}")
        print(f"{GREEN}Deleted {total_files_deleted} file(s) from {success_count}/{len(groups_to_process)} video group(s).{RESET}")
    else:
        # Check or Run mode
        success_count = 0
        delete_after = hasattr(args, 'delete') and args.delete
        for idx, group in enumerate(groups_to_process, 1):
            output_file = create_output_filename(group[0], args.output_dir if args.command == 'run' else '.')

            if join_videos(
                group,
                output_file,
                dry_run=is_check_mode,
                group_num=idx,
                total_groups=len(groups_to_process),
                delete_after=delete_after
            ):
                success_count += 1

        # Summary
        print(f"\n{CYAN}{'='*60}{RESET}")
        total_elapsed = time.time() - total_start_time
        print(f"{MAGENTA}⏱ Total elapsed time: {format_elapsed_time(total_elapsed)}{RESET}")
        if is_check_mode:
            print(f"{BLUE}Check complete. Found {len(groups)} split video group(s) to process.{RESET}")
        else:
            print(f"{GREEN}Processed {success_count}/{len(groups_to_process)} video group(s) successfully.{RESET}")

if __name__ == "__main__":
    main()
