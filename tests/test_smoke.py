"""GUI smoke test: the Load example path, exercised headlessly.

Skips cleanly when no display/Tk is available (e.g. a bare CI shell);
under a display (xvfb locally, the Windows runner in CI) it verifies
the app builds, loads the example, and recovers coordinates.
"""

import pytest

tk = pytest.importorskip("tkinter")


def test_app_smoke_load_example():
    from netadjust.app import NetAdjustApp, run_smoke

    try:
        root = tk.Tk()
    except Exception:
        pytest.skip("Tk display not available")
    root.destroy()

    assert run_smoke() == 0

    root = tk.Tk()
    try:
        app = NetAdjustApp(root)
        app.load_example()
        root.update_idletasks()
        assert len(app.results) == 2  # 2D network + 1D level network
        assert len(app.coord_tree.get_children()) >= 5
        assert app.report_text.get("1.0", "end").strip()
    finally:
        root.destroy()
