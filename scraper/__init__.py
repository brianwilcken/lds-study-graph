"""Scraper for General Conference talks from the Church of Jesus Christ of Latter-day Saints.

The official archive (https://www.churchofjesuschrist.org/study/general-conference)
hosts General Conference sessions from the early 1970s to the present.
"""

from scraper.scraper import ConferenceScraper
from scraper.models import Talk, Conference

__version__ = "0.1.0"
__all__ = ["ConferenceScraper", "Talk", "Conference"]