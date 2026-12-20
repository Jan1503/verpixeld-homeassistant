"""Constants of the verpixeld integration."""

from datetime import timedelta
import logging

DOMAIN = "verpixeld"
LOGGER = logging.getLogger(__package__)

# Without events, and as a safety net while they come.
POLL_INTERVAL = timedelta(seconds=5)
CHECK_INTERVAL = timedelta(seconds=30)
# Seconds between two tries to get events from a wall.
EVENTS_RETRY = 5.0
LIBRARY_INTERVAL = timedelta(minutes=1)
EXTENSIONS_INTERVAL = timedelta(minutes=10)

# First entry of the list of extensions. Its text comes from the translations.
OPTION_OFF = "off"

SUBENTRY_PRESET = "preset"

# What the host has to know for everything in here, and the version that does.
NEEDED_API = 3
NEEDED_VERSION = "2026.12.2"

# The extension of the host that draws dashboards and lists of entities.
DASHBOARD_EXTENSION = "HA Dashboard"
