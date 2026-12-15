"""New user-visible text cannot slip in untranslated: a literal handed straight to a Qt/UI sink fails here."""

from pathlib import Path

from dualsense_health.i18n import scan

ROOT = scan.PKG
ALLOW = scan.load_allow(Path(__file__).with_name("i18n_allow.txt"))


def test_no_ui_literal_bypasses_tr():
    paths = sorted((ROOT / "ui").rglob("*.py")) + [ROOT / "about.py"]
    bad = scan.unwrapped(paths, ALLOW)
    assert not bad, f"{len(bad)} unwrapped, e.g.\n" + "\n".join(bad[:12])


def test_the_scanner_itself_sees_the_usual_mistakes(tmp_path):
    f = tmp_path / "w.py"
    f.write_text(
        'lab.setText("Hello there")\nPill(f"Go {n}")\nQLabel("Rate: " + x)\nlab.setText(tr("ok"))\nlab.setText("")\n'
        'lab.setText("<b></b>")\nsetObjectName("secondary")\n'
    )
    bad = scan.unwrapped([f], root=tmp_path)
    assert len(bad) == 3, bad
