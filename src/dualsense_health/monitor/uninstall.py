"""Clean up before the app's files are removed (§84). An installer's uninstaller runs:

    DualHealth.exe --uninstall                keep the history (the default: a reinstall carries on, §59)
    DualHealth.exe --uninstall --remove-data  also delete the data folder (history, settings, calibrations, logs)

From source: `python -m dualsense_health.monitor.uninstall [--remove-data]`.

Steps: stop the background tracker (it would hold DualHealth.exe open and block the uninstaller), remove the login
entry (a Run value or LaunchAgent pointing at deleted files), and, only when asked, delete the data folder. It never
touches the controller. With the app window open it refuses (exit code 2): the app would rewrite what was deleted.
"""

from __future__ import annotations

import shutil
import sys

from ..i18n import tr

OPEN_APP = 2


def run(remove_data: bool = False) -> tuple[int, list[str]]:
    """(exit code, what was done in plain words). Never raises."""
    from . import autostart, control, lease

    done: list[str] = []
    try:
        if lease.app_is_open():
            return OPEN_APP, [tr("DualHealth is open: close it first, then uninstall again.")]
    except Exception:  # noqa: BLE001 - can't tell: carry on, the steps below are safe either way
        pass
    try:
        was = control.running_pid()
        control.stop(everything=True)  # also clears the setting, the translator and the login entry
        done.append(tr("Stopped background tracking.") if was else tr("Background tracking was not running."))
    except Exception as exc:  # noqa: BLE001
        done.append(tr("Could not stop background tracking ({reason}).", reason=type(exc).__name__))
    try:
        from ..translator import hidhide

        if hidhide.recover_quietly():  # the Xbox translator's hiding, if a crash left it (only DualHealth's entries)
            done.append(tr("Showed the DualSense to games again (HidHide)."))
    except Exception:  # noqa: BLE001
        pass
    autostart.disable()  # again, in case the settings file was unreadable
    done.append(tr("Removed the start-at-login entry.") if not autostart.is_enabled()
                else tr("Could not remove the start-at-login entry."))
    if remove_data:
        done.extend(_remove_data())
    else:
        from ..storage.paths import data_dir

        done.append(tr("Kept your history and settings in {folder}.", folder=str(data_dir())))
    return 0, done


def _remove_data() -> list[str]:
    from .. import applog
    from ..storage.paths import data_dir

    d = data_dir()
    applog.close()  # our own log files must be closed before their folder can go (Windows)
    shutil.rmtree(d, ignore_errors=True)
    out = [tr("Deleted {folder}.", folder=str(d)) if not d.exists()
           else tr("Some files in {folder} could not be deleted (in use?).", folder=str(d))]
    if sys.platform == "win32":  # an old build kept its theme in the registry (QSettings)
        try:
            import winreg

            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\DualSenseHealth\DualSenseHealth")
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\DualSenseHealth")
            out.append(tr("Removed the old theme setting from the registry."))
        except OSError:
            pass
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    code, done = run(remove_data="--remove-data" in args)
    if sys.stdout is not None:  # the packaged app is windowed: no console to print to
        for line in done:
            print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
