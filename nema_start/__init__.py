"""Nema Start: the application menu of Nema Desktop."""
import os

__version__ = "1.2.1"
APP_ID = "org.helwan.NemaStart"


def find_asset(name):
    """Path of a bundled file, both when installed and in a source checkout."""
    here = os.path.dirname(os.path.abspath(__file__))
    lib_dir = os.path.dirname(here)                     # <prefix>/lib/nema-start
    prefix = os.path.dirname(os.path.dirname(lib_dir))  # <prefix>
    for path in (os.path.join(prefix, "share", "nema-start", name),
                 os.path.join(lib_dir, "assets", name)):
        if os.path.exists(path):
            return path
    return None
