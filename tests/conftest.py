import os

os.environ.setdefault("DOCCHASE_SESSION_SECRET", "test-session-secret-0123456789")
os.environ.setdefault(
    "DOCCHASE_PRESETS_DIR", os.path.join(os.path.dirname(__file__), "..", "config", "presets")
)
