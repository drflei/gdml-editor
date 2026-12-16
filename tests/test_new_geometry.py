"""Tests for creating and saving an untitled world-only geometry."""

import pytest

tk = pytest.importorskip("tkinter")
try:
    from pyg4ometry import geant4 as g4, gdml
except (ImportError, OSError) as exc:
    pytest.skip(f"pyg4ometry is unavailable: {exc}", allow_module_level=True)

import gdml_editor.gui as gui


@pytest.fixture
def app(monkeypatch, tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    monkeypatch.setattr(gui.Path, "home", lambda: tmp_path)
    instance = gui.GDMLEditorApp(root)
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *args, **kwargs: None)
    yield instance
    root.destroy()


def test_new_menu_creates_world_and_save_round_trip(app, monkeypatch, tmp_path):
    updates = []
    monkeypatch.setattr(app, "_update_viewer", lambda: updates.append(True))
    assert app.file_menu.entrycget("New", "state") == "normal"
    app.file_menu.invoke("New")
    registry = app.registry
    world = registry.getWorldVolume()
    assert world is app.world_lv
    assert set(registry.logicalVolumeDict) == {"world"}
    assert not registry.physicalVolumeDict
    assert world.material.name == "G4_AIR"
    assert [world.solid.evaluateParameter(getattr(world.solid, name)) for name in ("pX", "pY", "pZ")] == [1000, 1000, 1000]
    assert world.solid.lunit == "mm"
    assert app.gdml_file is None and app.modified
    assert app.volume_rows[app.volume_tree.selection()[0]] == ("world", None, None)
    assert app.volume_name_var.get() == "world"
    assert str(app.edit_solid_button["state"]) == "normal"
    assert str(app.physical_new_button["state"]) == "normal"
    assert app.file_menu.entrycget("Save", "state") == "normal"
    assert app.edit_menu.entrycget("Insert Volume...", "state") == "normal"
    assert app.view_menu.entrycget("View in VTK", "state") == "normal"
    assert updates == [True]

    path = tmp_path / "new.gdml"
    monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **kwargs: str(path))
    app.save_gdml()
    assert app.gdml_file == str(path) and not app.modified
    reloaded = gdml.Reader(str(path)).getRegistry()
    assert list(reloaded.logicalVolumeDict) == ["world"]
    assert not reloaded.physicalVolumeDict
    assert reloaded.getWorldVolume().material.name == "G4_AIR"
    assert float(reloaded.getWorldVolume().solid.pX) == 1000


def test_new_and_open_respect_unsaved_changes(app, monkeypatch, tmp_path):
    app.new_gdml()
    original = app.registry
    app.search_var.set("missing")
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *args, **kwargs: False)
    app.new_gdml()
    assert app.registry is original
    assert app.search_var.get() == "missing"

    path = tmp_path / "existing.gdml"
    writer = gdml.Writer()
    writer.addDetector(original)
    writer.write(str(path))
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **kwargs: str(path))
    app.open_gdml()
    assert app.registry is original
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *args, **kwargs: True)
    app.open_gdml()
    assert app.registry is not original
    assert not app.modified and app.gdml_file == str(path)
    assert app.search_var.get() == ""
    assert app.volume_rows[app.volume_tree.selection()[0]] == ("world", None, None)

    app.new_gdml()
    assert app.gdml_file is None and app.modified
    assert app.volume_rows[app.volume_tree.selection()[0]] == ("world", None, None)


def test_failed_save_as_does_not_set_filename(app, monkeypatch, tmp_path):
    app.new_gdml()
    path = tmp_path / "missing" / "new.gdml"
    monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **kwargs: str(path))
    errors = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    app.save_gdml()
    assert app.gdml_file is None and app.modified
    assert errors


def test_new_world_accepts_inserted_volume(app, monkeypatch):
    app.new_gdml()
    dialog_class = gui.InsertVolumeDialog

    def open_dialog(parent, registry, world):
        dialog = dialog_class(parent, registry, world)
        dialog.material_var.set("G4_AIR")
        parent.after_idle(dialog.insert_volume)
        return dialog

    monkeypatch.setattr(gui, "InsertVolumeDialog", open_dialog)
    app.edit_menu.invoke("Insert Volume...")
    assert "new_volume" in app.registry.logicalVolumeDict
    assert app.world_lv.daughterVolumes[0].logicalVolume.name == "new_volume"
    assert app.volume_rows[app.volume_tree.selection()[0]] == ("pv", "new_volume_pv", None)


def test_new_geometry_failure_keeps_current_document(app, monkeypatch):
    app.new_gdml()
    original = app.registry
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *args, **kwargs: True)
    errors = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))

    def fail():
        raise ValueError("registry unavailable")

    monkeypatch.setattr(g4, "Registry", fail)
    app.new_gdml()
    assert app.registry is original and app.modified
    assert errors and "registry unavailable" in errors[0][1]
