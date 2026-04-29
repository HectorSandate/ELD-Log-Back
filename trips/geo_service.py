"""
Free geocoding (Nominatim/OpenStreetMap) and routing (OSRM).
No API keys required.
"""

import requests
from typing import Tuple, List

NOMINATIM = 'https://nominatim.openstreetmap.org/search'
OSRM      = 'http://router.project-osrm.org/route/v1/driving'

# Nominatim requires a meaningful User-Agent to avoid blocks
HEADERS = {'User-Agent': 'LogisticsTripPlanner/1.0 (education project)'}


def geocode(address: str) -> Tuple[float, float]:
    """Return (lat, lng) for a free-text address."""
    resp = requests.get(
        NOMINATIM,
        params={'q': address, 'format': 'json', 'limit': 1},
        headers=HEADERS,
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    if not data:
        raise ValueError(f'Could not geocode address: "{address}"')
    return float(data[0]['lat']), float(data[0]['lon'])


def get_route(coords: List[Tuple[float, float]]) -> dict:
    """
    Get road distance and geometry for an ordered list of (lat, lng) points.
    Uses OSRM's public demo server (fine for dev/low volume).
    """
    coord_str = ';'.join(f'{lng},{lat}' for lat, lng in coords)
    resp = requests.get(
        f'{OSRM}/{coord_str}',
        params={'overview': 'full', 'geometries': 'geojson'},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()

    if data.get('code') != 'Ok':
        raise ValueError('OSRM routing failed — check coordinates.')

    route = data['routes'][0]
    legs  = route['legs']
    M2MI  = 0.000621371

    return {
        'geometry':             route['geometry']['coordinates'],   # [[lng,lat],...]
        'leg_distances_miles':  [leg['distance'] * M2MI for leg in legs],
        'total_distance_miles': route['distance'] * M2MI,
        'estimated_hours':      route['duration'] / 3600,
    }
