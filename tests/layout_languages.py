"""The languages the GUI layout tests run in.

A test that checks nothing is cut off, runs off the side or moves runs in
these three rather than in every language: each language there builds real
windows, so every language made those files the slowest in the suite. English
is the source text, French has the longest texts (110,000 characters in its
ui.json against English's 77,000; German, Portuguese and Italian are close
behind) and Japanese is the one CJK script with wide glyphs. A test of what a
language's text says (that it is there, translated, or shaped as the others)
still reads every language: it builds no window and takes no time.
"""

LAYOUT_LANGUAGES = ("english", "french", "japanese")
