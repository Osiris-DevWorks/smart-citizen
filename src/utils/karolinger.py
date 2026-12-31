"""The links for the Karolinger Guides collaboration (#602).

One place for them, so the footer logo, the Help panel and the guided tour's
last step all open the same pages.
"""

# The Karolinger Guides site (footer logo and Help).
KAROLINGER_GUIDES_URL = "https://karolinger.games/en/"

# Karolinger's video guide to Smart Citizen (4.1.2): the German video for the
# German app, the English one for every other language. The tour's last step
# and Help open it.
KAROLINGER_VIDEO_URL = "https://youtu.be/gjXNRW8KClo"
KAROLINGER_VIDEO_URLS = {
    "german": "https://youtu.be/LTZ4KxaNElw",
}

# HELP.md (every language) writes the links as these tokens, which the Help
# panel swaps for the links, so the links live only here.
GUIDES_URL_TOKEN = "{KAROLINGER_GUIDES_URL}"
VIDEO_URL_TOKEN = "{KAROLINGER_VIDEO_URL}"


def video_url(language: str) -> str:
    """The video guide for the app's *language* (its folder name)."""
    return KAROLINGER_VIDEO_URLS.get(language, KAROLINGER_VIDEO_URL)


def with_guides_url(markdown: str, language: str = "english") -> str:
    """Return *markdown* with the link tokens replaced by the links, the
    video's in *language*."""
    return (markdown.replace(GUIDES_URL_TOKEN, KAROLINGER_GUIDES_URL)
            .replace(VIDEO_URL_TOKEN, video_url(language)))
