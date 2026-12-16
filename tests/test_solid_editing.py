"""Tests for editing primitive solids without changing shared geometry."""

import pytest

pytest.importorskip("tkinter")
try:
    from pyg4ometry import geant4 as g4, gdml
except (ImportError, OSError) as exc:
    pytest.skip(f"pyg4ometry is unavailable: {exc}", allow_module_level=True)

import gdml_editor.gui as gui
from gdml_editor.gui import SOLID_PARAMETERS, edit_solid_parameters, solid_parameter_text


def parameters(solid):
    return {
        name: solid_parameter_text(getattr(solid, name), solid.registry)
        for name, _ in SOLID_PARAMETERS[type(solid).__name__]
    }


@pytest.mark.parametrize(
    "shape,args,field,new_value",
    [
        ("Box", (10, 20, 30), "pX", "15"),
        ("Tubs", (1, 5, 10, 0, 360), "pRMax", "7"),
        ("Cons", (0, 4, 1, 5, 10, 0, 360), "pRmax2", "7"),
        ("Sphere", (0, 5, 0, 360, 0, 180), "pRmax", "7"),
        ("Torus", (1, 5, 10, 0, 360), "pRtor", "12"),
    ],
)
def test_edit_primitive_and_round_trip(tmp_path, shape, args, field, new_value):
    registry = g4.Registry()
    kwargs = {"lunit": "cm"}
    if shape != "Box":
        kwargs["aunit"] = "deg"
    solid = getattr(g4.solid, shape)("original", *args, registry, **kwargs)
    world = g4.LogicalVolume(solid, "G4_AIR", "world", registry)
    registry.setWorld(world)
    values = parameters(solid)
    values[field] = new_value

    assert edit_solid_parameters(registry, world, values)
    assert world.solid.evaluateParameter(getattr(world.solid, field)) == float(new_value)
    assert world.solid.lunit == "cm"
    if shape != "Box":
        assert world.solid.aunit == "deg"
    assert world.mesh.solid is world.solid

    path = tmp_path / "edited.gdml"
    writer = gdml.Writer()
    writer.addDetector(registry)
    writer.write(str(path))
    reloaded = gdml.Reader(str(path)).getRegistry().getWorldVolume().solid
    assert reloaded.evaluateParameter(getattr(reloaded, field)) == float(new_value)
    assert reloaded.lunit == "cm"


def test_shared_solid_isolated_and_expression_preserved(tmp_path):
    registry = g4.Registry()
    width = gdml.Constant("width", "10", registry)
    solid = g4.solid.Box("shared", width, 20, 30, registry)
    first = g4.LogicalVolume(solid, "G4_AIR", "first", registry)
    second = g4.LogicalVolume(solid, "G4_AIR", "second", registry)
    first.overlapChecked = second.overlapChecked = True
    values = parameters(solid)
    assert values["pX"] == "width"
    values["pY"] = "width*3"

    assert edit_solid_parameters(registry, first, values)
    assert first.solid.pX is width
    assert first.solid.evaluateParameter(first.solid.pY) == 30
    assert second.solid is solid
    assert second.mesh.solid is solid
    assert not first.overlapChecked and not second.overlapChecked
    registry.setWorld(first)
    path = tmp_path / "expressions.gdml"
    writer = gdml.Writer()
    writer.addDetector(registry)
    writer.write(str(path))
    reloaded = gdml.Reader(str(path)).getRegistry().getWorldVolume().solid
    assert solid_parameter_text(reloaded.pX, reloaded.registry) == "width"
    assert solid_parameter_text(reloaded.pY, reloaded.registry) == "width*3"


def test_invalid_or_unchanged_input_does_not_modify_geometry():
    registry = g4.Registry()
    solid = g4.solid.Box("box", 10, 20, 30, registry)
    volume = g4.LogicalVolume(solid, "G4_AIR", "world", registry)
    values = parameters(solid)
    assert not edit_solid_parameters(registry, volume, values)
    for bad in ("0", "-2", "unknown_variable"):
        values["pX"] = bad
        with pytest.raises(ValueError):
            edit_solid_parameters(registry, volume, values)
        assert volume.solid is solid
        assert set(registry.solidDict) == {"box"}


def test_ui_edits_selected_volume(monkeypatch, tmp_path):
    import tkinter as tk

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    monkeypatch.setattr(gui.Path, "home", lambda: tmp_path)
    try:
        app = gui.GDMLEditorApp(root)
        registry = g4.Registry()
        solid = g4.solid.Box("box", 10, 20, 30, registry)
        world = g4.LogicalVolume(solid, "G4_AIR", "world", registry)
        registry.setWorld(world)
        app.registry, app.world_lv = registry, world
        app.populate_volume_tree()
        app.volume_tree.selection_set(next(i for i, key in app.volume_rows.items() if key[0] == "world"))
        app.on_volume_select(None)
        assert str(app.edit_solid_button["state"]) == "normal"

        original_dialog = gui.EditSolidDialog

        def open_and_apply(parent, reg, volume):
            dialog = original_dialog(parent, reg, volume)
            dialog.variables["pX"].set("25")
            root.after_idle(dialog.apply)
            return dialog

        monkeypatch.setattr(gui, "EditSolidDialog", open_and_apply)
        app.edit_solid_button.invoke()
        assert app.modified
        assert world.solid.evaluateParameter(world.solid.pX) == 25
        assert "pX: 25" in app.info_text.get("1.0", "end")
    finally:
        root.destroy()
