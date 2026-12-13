"""Constants of the verpixeld integration."""

from datetime import timedelta
import logging

DOMAIN = "verpixeld"
LOGGER = logging.getLogger(__package__)

STATE_INTERVAL = timedelta(seconds=5)
LIBRARY_INTERVAL = timedelta(minutes=1)
EXTENSIONS_INTERVAL = timedelta(minutes=10)

# First entry of the list of extensions. Its text comes from the translations.
OPTION_OFF = "off"
