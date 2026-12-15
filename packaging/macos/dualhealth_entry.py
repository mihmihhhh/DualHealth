"""PyInstaller entry point: one DualHealth executable for the app, `--tracker` and `--games-check` (dualsense_health.launch)."""

from dualsense_health.launch import run

if __name__ == "__main__":
    run()
