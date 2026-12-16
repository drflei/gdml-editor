"""Physical placement editing, insertion, removal, and GDML persistence."""

import pytest

tk = pytest.importorskip("tkinter")
try:
    from pyg4ometry import geant4 as g4, gdml
except (ImportError, OSError) as exc:
    pytest.skip(f"pyg4ometry is unavailable: {exc}", allow_module_level=True)

import gdml_editor.gui as gui


def geometry():
    registry = g4.Registry()
    world = g4.LogicalVolume(g4.solid.Box("world_s", 100, 100, 100, registry),
                             "G4_AIR", "world", registry)
    child = g4.LogicalVolume(g4.solid.Box("child_s", 10, 10, 10, registry),
                             "G4_AIR", "child", registry)
    registry.setWorld(world)
    return registry, world, child


def values(position=("0", "0", "0"), rotation=("0", "0", "0")):
    return {"position": list(position), "rotation": list(rotation)}


def test_placements_edit_insert_remove_and_round_trip(tmp_path):
    registry, world, child = geometry()
    gdml.Constant("offset", "2", registry)
    position = gdml.Position("shared_pos", "offset", "0", "0", "cm", registry)
    rotation = gdml.Rotation("shared_rot", "0", "0", "90", "deg", registry)
    first = g4.PhysicalVolume(rotation, position, child, "first", world, registry,
                              copyNumber=3, scale=[1, 2, 1])
    second = g4.PhysicalVolume(rotation, position, child, "second", world, registry)
    assert not gui.edit_physical_volume(registry, first, "first",
                                        values(("offset", "0", "0"), ("0", "0", "90")), 3)
    assert first.position is position
    assert gui.edit_physical_volume(registry, first, "renamed",
                                    values(("offset", "3", "0"), ("0", "0", "90")), 7)
    assert second.position is position
    assert first.rotation is rotation
    assert first.scale.eval() == [1, 2, 1]
    assert world._daughterVolumesDict["renamed"] is first
    assert "first" not in world._daughterVolumesDict

    third = gui.insert_physical_volume(registry, "third", world, child,
                                       values(("10", "0", "0")),
                                       {"position": "mm", "rotation": "rad"}, 4)
    gui.remove_physical_volume(registry, second)
    assert world.daughterVolumes == [first, third]
    assert "second" not in world._daughterVolumesDict
    assert registry.logicalVolumeDict["child"] is child

    path = tmp_path / "placements.gdml"
    writer = gdml.Writer()
    writer.addDetector(registry)
    writer.write(str(path))
    reloaded = gdml.Reader(str(path)).getRegistry()
    pv = reloaded.physicalVolumeDict["renamed"]
    assert pv.position.unit == "cm"
    assert pv.position.eval() == pytest.approx([20, 30, 0])
    assert pv.rotation.eval() == pytest.approx([0, 0, 90 * 3.141592653589793 / 180])
    assert pv.copyNumber == 7
    assert pv.scale.eval() == [1, 2, 1]
    assert set(reloaded.physicalVolumeDict) == {"renamed", "third"}


def test_invalid_placement_changes_are_atomic():
    registry, world, child = geometry()
    first = gui.insert_physical_volume(registry, "first", world, child, values(),
                                       {"position": "mm", "rotation": "rad"}, 0)
    original = first.position
    with pytest.raises(ValueError):
        gui.edit_physical_volume(registry, first, "changed", values(("missing", "0", "0")), 0)
    assert first.position is original
    assert first.name == "first"
    with pytest.raises(ValueError, match="recursive"):
        gui.insert_physical_volume(registry, "cycle", child, world, values(),
                                   {"position": "mm", "rotation": "rad"}, 0)
    with pytest.raises(ValueError, match="unique"):
        gui.insert_physical_volume(registry, "first", world, child, values(),
                                   {"position": "mm", "rotation": "rad"}, 0)
    assert list(registry.physicalVolumeDict) == ["first"]


def test_removal_rejects_border_surface_referencing_unreachable_descendant():
    registry, world, child = geometry()
    leaf = g4.LogicalVolume(g4.solid.Box("leaf_s", 1, 1, 1, registry),
                            "G4_AIR", "leaf", registry)
    parent_pv = g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "parent", world, registry)
    leaf_pv = g4.PhysicalVolume([0, 0, 0], [0, 0, 0], leaf, "leaf_pv", child, registry)
    other_pv = g4.PhysicalVolume([0, 0, 0], [20, 0, 0], leaf, "other", world, registry)
    optical = g4.solid.OpticalSurface("optical", "polished", "glisur",
                                     "dielectric_dielectric", 1, registry)
    g4.BorderSurface("border", other_pv, leaf_pv, optical, registry)
    with pytest.raises(ValueError, match="border"):
        gui.remove_physical_volume(registry, parent_pv)
    assert world.daughterVolumes == [parent_pv, other_pv]
    assert registry.physicalVolumeDict["parent"] is parent_pv


def test_physical_tab_workflow(monkeypatch, tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    monkeypatch.setattr(gui.Path, "home", lambda: tmp_path)
    try:
        registry, world, child = geometry()
        app = gui.GDMLEditorApp(root)
        app.registry, app.world_lv = registry, world
        app.populate_volume_tree()
        updates = []
        monkeypatch.setattr(app, "_update_viewer", lambda: updates.append(True))
        app.physical_new_button.invoke()
        app.physical_vars["name"].set("placement")
        app.physical_vars["child"].set("child")
        app.physical_vars["position"][0].set("12")
        app.physical_apply_button.invoke()
        assert registry.physicalVolumeDict["placement"].position.eval() == [12, 0, 0]
        assert app.volume_rows[app.volume_tree.selection()[0]] == ("pv", "placement", None)
        app.physical_vars["name"].set("renamed")
        app.physical_vars["copy"].set("5")
        app.physical_apply_button.invoke()
        assert registry.physicalVolumeDict["renamed"].copyNumber == 5
        monkeypatch.setattr(gui.messagebox, "askyesno", lambda *args, **kwargs: True)
        app.physical_remove_button.invoke()
        assert not registry.physicalVolumeDict
        assert "child" not in registry.logicalVolumeDict
        assert app.modified and len(updates) == 3
    finally:
        root.destroy()


def test_last_placement_cascades_and_preserves_shared_definitions(tmp_path):
    registry, world, child = geometry()
    leaf = g4.LogicalVolume(g4.solid.Box("leaf_s", 1, 1, 1, registry),
                            "G4_AIR", "leaf", registry)
    shared = g4.LogicalVolume(g4.solid.Box("shared_s", 1, 1, 1, registry),
                              "G4_AIR", "shared", registry)
    parent_pv = g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "parent", world, registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], leaf, "leaf_pv", child, registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], shared, "nested_shared", child, registry)
    remaining = g4.PhysicalVolume([0, 0, 0], [10, 0, 0], shared, "remaining", world, registry)

    removed = gui.remove_physical_volume(registry, parent_pv)
    assert {lv.name for lv in removed} == {"child", "leaf"}
    assert set(registry.logicalVolumeDict) == {"world", "shared"}
    assert registry.physicalVolumeDict == {"remaining": remaining}
    assert world.daughterVolumes == [remaining]
    assert registry.logicalVolumeUsageCountDict["shared"] == 1
    assert registry.volumeTypeCountDict["physicalVolume"] == 1
    assert registry.volumeTypeCountDict["logicalVolume"] == 2
    assert registry.materialUsageCount["G4_AIR"] == 2
    assert "child_s" in registry.solidDict

    path = tmp_path / "removed.gdml"
    writer = gdml.Writer()
    writer.addDetector(registry)
    writer.write(str(path))
    reloaded = gdml.Reader(str(path)).getRegistry()
    assert set(reloaded.logicalVolumeDict) == {"world", "shared"}
    assert set(reloaded.physicalVolumeDict) == {"remaining"}


def test_skin_surface_blocks_cascading_removal_without_mutation():
    registry, world, child = geometry()
    placement = g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "parent", world, registry)
    optical = g4.solid.OpticalSurface("optical", "polished", "glisur",
                                     "dielectric_dielectric", 1, registry)
    g4.SkinSurface("skin", child, optical, registry)
    with pytest.raises(ValueError, match="skin"):
        gui.remove_physical_volume(registry, placement)
    assert registry.logicalVolumeDict["child"] is child
    assert registry.physicalVolumeDict["parent"] is placement
    assert world.daughterVolumes == [placement]


def test_replica_reference_keeps_logical_volume():
    registry, world, child = geometry()
    placement = g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "one", world, registry)
    replica = g4.ReplicaVolume("copies", child, world, g4.ReplicaVolume.Axis.kXAxis,
                               2, 10, registry=registry)
    assert gui.remove_physical_volume(registry, placement) == []
    assert registry.logicalVolumeDict["child"] is child
    assert registry.physicalVolumeDict["copies"] is replica
    assert registry.logicalVolumeUsageCountDict["child"] == 1


def test_removal_confirmation_reports_cascade_and_cancel(monkeypatch, tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    monkeypatch.setattr(gui.Path, "home", lambda: tmp_path)
    try:
        registry, world, child = geometry()
        placement = g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "one", world, registry)
        app = gui.GDMLEditorApp(root)
        app.registry, app.world_lv = registry, world
        app.populate_volume_tree(select=("pv", "one", None))
        messages = []
        monkeypatch.setattr(gui.messagebox, "askyesno",
                            lambda title, message, **kwargs: messages.append(message) or False)
        app.physical_remove_button.invoke()
        assert registry.physicalVolumeDict["one"] is placement
        assert registry.logicalVolumeDict["child"] is child
        assert "child" in messages[0] and "logical volume" in messages[0]
        assert not app.modified
    finally:
        root.destroy()
