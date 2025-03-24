# rizz/__init__.py
from __future__ import absolute_import, unicode_literals

# Version information
__version__ = "0.1.0"
__version_info__ = tuple(
    int(num) if num.isdigit() else num
    for num in __version__.replace("-", ".", 1).split(".")
)

# We'll set up Celery in the celery.py file instead of importing it here
# to avoid circular imports
__all__ = ()
