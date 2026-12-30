"""One installation calendar for inspection totals, record filters and drift alerts.

The zone and the forms of a time are decided in ``backend/site_time.py``. These names stay for their callers.
"""
from backend import site_time

server_zone = site_time.zone
zone_name = site_time.zone_name
midnight_utc = site_time.midnight
