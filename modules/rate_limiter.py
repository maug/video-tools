"""
Rate limiting module using Token Bucket algorithm for bandwidth throttling.
"""
import time
import threading
from typing import Optional


class TokenBucket:
    """
    Token bucket algorithm for rate limiting.

    Provides smooth bandwidth throttling with configurable burst capacity.
    """

    def __init__(self, rate_mb_per_sec: float, burst_multiplier: float = 2.0):
        """
        Initialize token bucket.

        Args:
            rate_mb_per_sec: Rate limit in megabytes per second (supports fractions like 0.2)
            burst_multiplier: Burst capacity as multiple of rate (default 2x)
        """
        self.rate_bytes_per_sec = rate_mb_per_sec * 1024 * 1024  # Convert MB to bytes
        self.capacity = self.rate_bytes_per_sec * burst_multiplier
        self.tokens = self.capacity
        self.timestamp = time.time()
        self.lock = threading.Lock()

        # Statistics
        self.total_bytes = 0
        self.start_time = time.time()

    def consume(self, num_bytes: int):
        """
        Consume tokens from bucket. Blocks if not enough tokens available.

        Args:
            num_bytes: Number of bytes to consume
        """
        with self.lock:
            while True:
                now = time.time()

                # Refill tokens based on elapsed time
                elapsed = now - self.timestamp
                self.tokens = min(
                    self.capacity,
                    self.tokens + elapsed * self.rate_bytes_per_sec
                )
                self.timestamp = now

                # If enough tokens, consume and return
                if num_bytes <= self.tokens:
                    self.tokens -= num_bytes
                    self.total_bytes += num_bytes
                    break

                # Calculate wait time for required tokens
                tokens_needed = num_bytes - self.tokens
                wait_time = tokens_needed / self.rate_bytes_per_sec

                # Release lock during sleep to allow other operations
                self.lock.release()
                time.sleep(min(wait_time, 0.1))  # Sleep in small increments
                self.lock.acquire()

    def get_current_speed(self) -> float:
        """
        Get current upload speed in MB/s.

        Returns:
            Current speed in MB/s
        """
        with self.lock:
            elapsed = time.time() - self.start_time
            if elapsed > 0:
                bytes_per_sec = self.total_bytes / elapsed
                return bytes_per_sec / (1024 * 1024)
            return 0.0

    def get_stats(self) -> dict:
        """
        Get statistics about rate limiting.

        Returns:
            Dictionary with statistics
        """
        with self.lock:
            elapsed = time.time() - self.start_time
            return {
                'total_bytes': self.total_bytes,
                'elapsed_seconds': elapsed,
                'average_speed_mbps': self.get_current_speed(),
                'configured_rate_mbps': self.rate_bytes_per_sec / (1024 * 1024),
                'tokens_available': self.tokens
            }


class BandwidthThrottler:
    """
    Simple bandwidth throttler using sliding window.

    Alternative to TokenBucket with simpler implementation.
    """

    def __init__(self, max_mb_per_sec: float):
        """
        Initialize bandwidth throttler.

        Args:
            max_mb_per_sec: Maximum megabytes per second (supports fractions)
        """
        self.max_bytes_per_sec = max_mb_per_sec * 1024 * 1024
        self.bytes_sent = 0
        self.window_start = time.time()
        self.lock = threading.Lock()

    def wait_if_needed(self, chunk_size: int):
        """
        Wait if bandwidth limit would be exceeded.

        Args:
            chunk_size: Size of data chunk in bytes
        """
        with self.lock:
            current_time = time.time()
            elapsed = current_time - self.window_start

            # Reset window every second
            if elapsed >= 1.0:
                self.bytes_sent = 0
                self.window_start = current_time
                elapsed = 0

            # Add chunk size
            self.bytes_sent += chunk_size

            # Calculate expected time for bytes sent
            expected_time = self.bytes_sent / self.max_bytes_per_sec

            # If we're ahead, sleep
            if expected_time > elapsed:
                sleep_time = expected_time - elapsed
                time.sleep(sleep_time)

    def get_current_speed(self) -> float:
        """
        Get current upload speed in MB/s.

        Returns:
            Current speed in MB/s
        """
        with self.lock:
            elapsed = time.time() - self.window_start
            if elapsed > 0:
                bytes_per_sec = self.bytes_sent / elapsed
                return bytes_per_sec / (1024 * 1024)
            return 0.0
