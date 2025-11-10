"""
Geocoding module for converting GPS coordinates to location names.
Uses Nominatim (OpenStreetMap) with rate limiting support.
"""
import time
from typing import Optional, Dict
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut, GeocoderServiceError, GeocoderUnavailable
import threading


class ReverseGeocoder:
    """
    Reverse geocoder with built-in rate limiting and caching.

    Uses Nominatim (OpenStreetMap) which has a 1 request/second limit.
    """

    def __init__(self, user_agent: str = "dji_youtube_uploader/1.0"):
        """
        Initialize reverse geocoder.

        Args:
            user_agent: User agent string for Nominatim
        """
        self.geolocator = Nominatim(
            user_agent=user_agent,
            timeout=10
        )
        self.last_request_time = 0
        self.min_delay = 1.0  # Nominatim requirement: 1 request per second
        self.lock = threading.Lock()
        self.cache = {}  # Simple cache: (lat, lon) -> location

    def _wait_for_rate_limit(self):
        """Ensure we don't exceed 1 request/second rate limit."""
        with self.lock:
            current_time = time.time()
            elapsed = current_time - self.last_request_time

            if elapsed < self.min_delay:
                sleep_time = self.min_delay - elapsed
                time.sleep(sleep_time)

            self.last_request_time = time.time()

    def _get_cache_key(self, latitude: float, longitude: float) -> tuple:
        """
        Generate cache key from coordinates (rounded to 4 decimal places).

        Args:
            latitude: Latitude
            longitude: Longitude

        Returns:
            Cache key tuple
        """
        return (round(latitude, 4), round(longitude, 4))

    def reverse_geocode(self, latitude: float, longitude: float,
                       retries: int = 3) -> Optional[Dict[str, str]]:
        """
        Convert GPS coordinates to location name.

        Args:
            latitude: Latitude
            longitude: Longitude
            retries: Number of retry attempts

        Returns:
            Dictionary with location information or None
        """
        # Check cache first
        cache_key = self._get_cache_key(latitude, longitude)
        if cache_key in self.cache:
            return self.cache[cache_key]

        for attempt in range(retries):
            try:
                # Rate limit
                self._wait_for_rate_limit()

                # Perform reverse geocoding
                location = self.geolocator.reverse(
                    f"{latitude}, {longitude}",
                    language='en',
                    exactly_one=True
                )

                if location:
                    address = location.raw.get('address', {})

                    # Extract hierarchical location info
                    city = (
                        address.get('city') or
                        address.get('town') or
                        address.get('village') or
                        address.get('municipality') or
                        address.get('county')
                    )

                    state = address.get('state')
                    country = address.get('country')

                    # Build location string
                    parts = []
                    if city:
                        parts.append(city)
                    if country:
                        parts.append(country)

                    location_str = ', '.join(parts) if parts else None

                    result = {
                        'formatted': location_str,
                        'full_address': location.address,
                        'city': city,
                        'state': state,
                        'country': country,
                        'latitude': latitude,
                        'longitude': longitude
                    }

                    # Cache result
                    self.cache[cache_key] = result

                    return result

                return None

            except GeocoderTimedOut:
                if attempt < retries - 1:
                    print(f"Geocoding timeout, retrying... (attempt {attempt + 1}/{retries})")
                    time.sleep(2 ** attempt)  # Exponential backoff
                    continue
                else:
                    print("Geocoding failed after retries (timeout)")
                    return None

            except (GeocoderServiceError, GeocoderUnavailable) as e:
                print(f"Geocoding service error: {e}")
                if attempt < retries - 1:
                    time.sleep(2 ** attempt)
                    continue
                return None

            except Exception as e:
                print(f"Unexpected geocoding error: {e}")
                return None

        return None

    def format_location_for_title(self, location_info: Optional[Dict[str, str]]) -> Optional[str]:
        """
        Format location information for video title.

        Args:
            location_info: Location dictionary from reverse_geocode

        Returns:
            Formatted string or None
        """
        if not location_info:
            return None

        return location_info.get('formatted')

    def clear_cache(self):
        """Clear the location cache."""
        self.cache = {}
