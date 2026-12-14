"""Cross-process contracts — imports nothing internal.

This is the ONLY module that other processes may import directly.
All versioned message shapes, enums, and IDs live here.
"""

# ──────────────────────────────────────────────────────────────────────
# Protocol version — bump ONLY when wire format changes (handshake breaks)
# ──────────────────────────────────────────────────────────────────────

PROTOCOL_VERSION = 1

# The product phase this build implements. RULE-A/B gates read it through
# orion.shared.phase_features; bump it with each completed phase.
CURRENT_PHASE = 5
