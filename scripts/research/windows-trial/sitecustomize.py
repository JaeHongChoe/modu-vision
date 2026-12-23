"""Trial instrument: applies winposix.py in every Python child when MV_TRIAL_SHIM names parts (Windows only)."""
import os

if os.name == "nt" and os.environ.get("MV_TRIAL_SHIM"):
    import winposix

    winposix.install({part.strip() for part in os.environ["MV_TRIAL_SHIM"].split(",") if part.strip()})
