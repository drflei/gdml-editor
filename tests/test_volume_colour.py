"""Tests for volume color editing and GDML persistence."""

import xml.etree.ElementTree as ET

import pytest

tk = pytest.importorskip("tkinter")
try:
    from pyg4ometry import geant4 as g4, gdml, visualisation
except (ImportError, OSError) as exc:
    pytest.skip(f"pyg4ometry is unavailable: {exc}", allow_module_level=True)

import gdml_editor.gui as gui
from gdml_editor.run_vtkviewer import apply_world_colour


def write_geometry(registry, path):
    writer = gdml.Writer()
    writer.addDetector(registry)
    writer.write(str(path))


def test_colour_edit_saved_and_reloaded(tmp_path, monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    monkeypatch.setattr(gui.Path, "home", lambda: tmp_path)
    try:
        registry = g4.Registry()
        world = g4.LogicalVolume(g4.solid.Box("world_s", 100, 100, 100, registry),
                                 "G4_AIR", "world", registry)
        child = g4.LogicalVolume(g4.solid.Box("child_s", 20, 20, 20, registry),
                                 "G4_AIR", "child", registry,
                                 auxiliary=[
                                     gdml.Auxiliary("bds_vrgba", "1 0.1 0.2 0.3 0.7"),
                                     gdml.Auxiliary("other", "keep"),
                                 ])
        g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "child_pv", world, registry)
        registry.setWorld(world)
        initial = tmp_path / "initial.gdml"
        write_geometry(registry, initial)
        registry = gdml.Reader(str(initial)).getRegistry()
        child = registry.logicalVolumeDict["child"]

        app = gui.GDMLEditorApp(root)
        app.registry, app.world_lv = registry, registry.getWorldVolume()
        app.populate_volume_tree()
        app.volume_tree.selection_set(next(i for i, key in app.volume_rows.items() if key == ("pv", "child_pv", None)))
        app.on_volume_select(None)
        assert app.volume_colour_var.get() == "#1a334c"
        updates = []
        monkeypatch.setattr(app, "_update_viewer", lambda: updates.append(True))
        monkeypatch.setattr(gui.colorchooser, "askcolor", lambda **kwargs: ((255, 0, 128), "#ff0080"))
        app.choose_colour_button.invoke()
        assert app.modified
        assert updates == [True]
        assert app.volume_colour_var.get() == "#ff0080"
        assert child.visOptions.alpha == pytest.approx(0.7)
        assert [(a.auxtype, a.auxvalue) for a in child.auxiliary] == [("other", "keep")]

        path = tmp_path / "edited.gdml"
        write_geometry(registry, path)
        edited = ET.parse(path).find("./structure/volume[@name='child']")
        assert len(edited.findall("./auxiliary[@auxtype='bds_vrgba']")) == 1
        reloaded = gdml.Reader(str(path)).getRegistry()
        options = reloaded.logicalVolumeDict["child"].visOptions
        assert options.colour == pytest.approx([1, 0, 128 / 255], abs=0.0001)
        assert options.alpha == pytest.approx(0.7)

        viewer = visualisation.VtkViewer()
        try:
            viewer.addLogicalVolume(reloaded.getWorldVolume())
            actor = next(a for a in viewer.actors if getattr(a, "name", "") == "child_pv_actor")
            assert actor.GetProperty().GetColor() == pytest.approx(options.colour)
        finally:
            viewer.renWin.Finalize()

        app.modified = False
        monkeypatch.setattr(gui.colorchooser, "askcolor", lambda **kwargs: (None, None))
        app.choose_colour_button.invoke()
        assert not app.modified
        assert updates == [True]

        app.volume_tree.selection_set(next(i for i, key in app.volume_rows.items() if key[0] == "world"))
        app.on_volume_select(None)
        assert app.volume_colour_var.get() == "Default"
        monkeypatch.setattr(gui.colorchooser, "askcolor", lambda **kwargs: ((51, 102, 153), "#336699"))
        app.choose_colour_button.invoke()
        assert app.world_lv.visOptions.alpha == pytest.approx(0.5)
        assert app.volume_colour_var.get() == "#336699"
        assert updates == [True, True]
    finally:
        root.destroy()


def test_world_colour_applied_to_viewer_boundary():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        registry = g4.Registry()
        world = g4.LogicalVolume(g4.solid.Box("world_s", 100, 100, 100, registry),
                                 "G4_AIR", "world", registry)
        world.setColour("#336699", alpha=0.5)
        viewer = visualisation.VtkViewer()
        try:
            viewer.addLogicalVolume(world)
            apply_world_colour(viewer, world)
            assert viewer.actors[0].GetProperty().GetColor() == pytest.approx([0.2, 0.4, 0.6])
        finally:
            viewer.renWin.Finalize()
    finally:
        root.destroy()
