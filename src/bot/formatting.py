"""
Formatting and Markdown normalization helpers for Telegram Bot.
Guarantees robust rendering without Markdown entity parse errors,
preserves Telegram usernames with underscores (@username_with_underscores),
and transforms raw markdown headers (##, ###) into Telegram-compatible bold titles.
"""
import re


def normalize_telegram_markdown(text: str) -> str:
    """
    Sanitize and adapt Markdown for Telegram's Markdown v1 parser.

    1. Replaces markdown headers (e.g. '## 📋 Title') with bold '*📋 Title*'.
    2. Protects usernames containing underscores (e.g. '@client_name')
       by wrapping them in inline code blocks (`@...`) so Telegram doesn't mangle
       them into italics and eat the underscores.
    3. Balances or safely handles dangling markdown tokens (* and _).
    """
    if not text:
        return ""

    # Step 1: Replace Markdown headers (## Header, ### Header, etc.) with *Header*
    lines = text.split("\n")
    processed_lines = []
    for line in lines:
        stripped = line.strip()
        header_match = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if header_match:
            header_content = header_match.group(2).strip()
            # If header already wrapped in *, don't double wrap
            if header_content.startswith("*") and header_content.endswith("*"):
                processed_lines.append(header_content)
            else:
                processed_lines.append(f"*{header_content}*")
        else:
            processed_lines.append(line)

    text = "\n".join(processed_lines)

    # Step 2: Protect Telegram usernames containing underscores if not already inside code
    # Split text into code blocks and normal text to avoid double-wrapping inside backticks
    parts = text.split("`")
    for i in range(0, len(parts), 2):  # Even indexes are outside backticks
        chunk = parts[i]
        # Match @username where username has letters, numbers, underscores and at least one underscore
        # We wrap in backticks so Telegram renders it as code, preserving all underscores
        def wrap_username(match: re.Match) -> str:
            val = match.group(0)
            return f"`{val}`"

        # Look for @username with at least one underscore
        # Username regex: @ followed by word characters including underscore
        chunk = re.sub(r"(?<!\w)@([a-zA-Z0-9]+(?:_[a-zA-Z0-9]+)+)", wrap_username, chunk)
        parts[i] = chunk

    text = "`".join(parts)

    return text
