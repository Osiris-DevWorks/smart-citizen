"""The link for the Karolinger Guides collaboration (#602).

One place for it, so the footer logo, the Help panel and the guided tour's
last step all open the same page.
"""

# The Karolinger Guides site (footer logo, Help and the tour's last step).
KAROLINGER_GUIDES_URL = "https://karolinger.games/en/"

# HELP.md (every language) writes the guides link as this token, which the
# Help panel swaps for KAROLINGER_GUIDES_URL, so the link lives only here.
GUIDES_URL_TOKEN = "{KAROLINGER_GUIDES_URL}"


def with_guides_url(markdown: str) -> str:
    """Return *markdown* with the guides link token replaced by the link."""
    return markdown.replace(GUIDES_URL_TOKEN, KAROLINGER_GUIDES_URL)
