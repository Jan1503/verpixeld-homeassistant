"""Constants of the verpixeld integration."""

import logging
from datetime import timedelta

DOMAIN = "verpixeld"
LOGGER = logging.getLogger(__package__)

STATE_INTERVAL = timedelta(seconds=5)
LIBRARY_INTERVAL = timedelta(minutes=1)
EXTENSIONS_INTERVAL = timedelta(minutes=10)

# What Home Assistant shows lies on a canvas of its own above the layout, so the layout stays as it is.
SHOW_CANVAS = "Home Assistant"
# Above the media player and the layout, below the toasts (340).
SHOW_Z_ORDER = 335
OPTION_OFF = "Off"
