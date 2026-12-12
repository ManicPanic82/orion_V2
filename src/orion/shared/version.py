"""Cross-process contracts — imports nothing internal.

This is the ONLY module that other processes may import directly.
All versioned message shapes, enums, and IDs live here.
"""

# ──────────────────────────────────────────────────────────────────────
# Protocol version — bump ONLY when wire format changes (handshake breaks)
# ──────────────────────────────────────────────────────────────────────

PROTOCOL_VERSION = 1
