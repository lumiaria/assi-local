APP_NAME = "assi-local"
__version__ = "5.4.18"


def display_version(version: str) -> str:
    """Keep the updater's three-part version, omitting a zero patch only in the UI."""
    return "ver" + version.removesuffix(".0")


DISPLAY_VERSION = display_version(__version__)
APP_TITLE = f"{APP_NAME} {DISPLAY_VERSION}"
