import os

os.environ.setdefault("MUK_SESSION_SECRET", "test-session-secret-0123456789")
os.environ.setdefault(
    "MUK_PRESETS_DIR", os.path.join(os.path.dirname(__file__), "..", "config", "presets")
)
