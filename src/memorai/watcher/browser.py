"""AppleScript-based active browser URL detection for macOS."""

from __future__ import annotations

import subprocess

# Maps the macOS app name (as reported by osascript) to the AppleScript
# snippet that returns the current URL from that browser's active tab.
# The snippet must return a bare URL string with no extra whitespace.
_BROWSER_SCRIPTS: dict[str, str] = {
    "Google Chrome": 'tell application "Google Chrome" to get URL of active tab of front window',
    "Brave Browser": 'tell application "Brave Browser" to get URL of active tab of front window',
    "Microsoft Edge": 'tell application "Microsoft Edge" to get URL of active tab of front window',
    "Arc": 'tell application "Arc" to get URL of active tab of front window',
    "Safari": 'tell application "Safari" to get URL of current tab of front window',
}

# AppleScript that returns the name of the frontmost application.
_FRONTMOST_APP_SCRIPT: str = (
    'tell application "System Events" to get name of first process whose frontmost is true'
)


def _run_script(script: str) -> str | None:
    """Run an osascript one-liner and return stdout, or None on any error."""
    try:
        result: subprocess.CompletedProcess[str] = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if result.returncode != 0:
            # Covers permission denied, no open windows, etc.
            return None
        return result.stdout.strip() or None
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None


def get_active_url() -> tuple[str, str] | None:
    """Return the URL of the active tab in the frontmost browser, or None.

    Returns None when:
    - The frontmost app is not a supported browser
    - The browser has no open window
    - macOS Automation permission has not been granted
    """
    app_name: str | None = _run_script(_FRONTMOST_APP_SCRIPT)
    if app_name is None:
        return None

    script: str | None = _BROWSER_SCRIPTS.get(app_name)
    if script is None:
        # Frontmost app is not a browser we support — not an error
        return None

    if not script:
        # entry is still empty — browser not yet implemented
        return None
    osascript: str | None = _run_script(script)
    if not osascript:
        return None
    return app_name, osascript
