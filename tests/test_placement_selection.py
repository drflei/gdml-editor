"""Selection of placements and generated copies in the split editor."""

import pytest

tk = pytest.importorskip("tkinter")
try:
    from pyg4ometry import geant4 as g4, gdml
except (ImportError, OSError) as exc:
    pytest.skip(f"pyg4ometry is unavailable: {exc}", allow_module_level=True)

import gdml_editor.gui as gui


@pytest.fixture
def editor(monkeypatch, tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    monkeypatch.setattr(gui.Path, "home", lambda: tmp_path)
    app = gui.GDMLEditorApp(root)
    registry = g4.Registry()
    world = g4.LogicalVolume(g4.solid.Box("world_s", 100, 100, 100, registry),
                             "G4_AIR", "world", registry)
    child = g4.LogicalVolume(g4.solid.Box("child_s", 10, 10, 10, registry),
                             "G4_AIR", "shared_lv", registry)
    registry.setWorld(world)
    app.registry, app.world_lv = registry, world
    monkeypatch.setattr(app, "_update_viewer", lambda: None)
    yield app, registry, world, child
    root.destroy()


def select(app, key):
    iid = next(iid for iid, row_key in app.volume_rows.items() if row_key == key)
    app.volume_tree.selection_set(iid)
    app.on_volume_select(None)


def test_distinct_placements_share_logical_editor_but_edit_independently(editor):
    app, registry, world, child = editor
    first = g4.PhysicalVolume([0, 0, 0], [1, 0, 0], child, "first", world, registry, copyNumber=3)
    second = g4.PhysicalVolume([0, 0, 0], [2, 0, 0], child, "second", world, registry, copyNumber=7)
    app.populate_volume_tree()
    select(app, ("pv", "second", None))
    assert app.volume_name_var.get() == "shared_lv"
    assert app.physical_vars["name"].get() == "second"
    assert app.physical_vars["copy"].get() == "7"
    assert float(app.physical_vars["position"][0].get()) == 2
    app.physical_vars["position"][0].set("8")
    app.physical_apply_button.invoke()
    assert second.position.eval()[0] == 8
    assert first.position.eval()[0] == 1
    assert app.volume_rows[app.volume_tree.selection()[0]] == ("pv", "second", None)

    select(app, ("pv", "first", None))
    app.volume_name_var.set("renamed_lv")
    app.rename_button.invoke()
    assert first.logicalVolume is second.logicalVolume
    assert second.logicalVolume.name == "renamed_lv"
    assert app.volume_rows[app.volume_tree.selection()[0]] == ("pv", "first", None)
    assert app.volume_name_var.get() == "renamed_lv"
    app.search_var.set("7")
    assert list(app.volume_rows.values()) == [("world", None, None), ("pv", "second", None)]
    select(app, ("pv", "second", None))
    assert app.physical_vars["copy"].get() == "7"
    app.search_var.set("no matching volume")
    assert app.volume_name_var.get() == ""
    assert str(app.physical_apply_button["state"]) == "disabled"


def test_generated_copies_are_selectable_and_read_only(editor):
    app, registry, world, child = editor
    replica = g4.ReplicaVolume("replicas", child, world, g4.ReplicaVolume.Axis.kXAxis,
                               3, 10, registry=registry)
    transforms = [
        [gdml.Rotation(f"r{i}", 0, 0, 0, "rad", registry, False),
         gdml.Position(f"p{i}", i * 2, 0, 0, "cm", registry, False)]
        for i in range(2)
    ]
    params = [g4.ParameterisedVolume.BoxDimensions(10 + i, 10, 10) for i in range(2)]
    g4.ParameterisedVolume("param", child, world, 2, params, transforms, registry)
    app.populate_volume_tree()
    assert all(("pv", "replicas", i) in app.volume_rows.values() for i in range(3))
    select(app, ("pv", "replicas", 2))
    assert app.volume_name_var.get() == "shared_lv"
    assert app.physical_vars["copy"].get() == "2"
    assert float(app.physical_vars["position"][0].get()) == pytest.approx(replica.transforms[2][1][0])
    assert "read-only" in app.physical_notice.get()
    assert all(str(entry["state"]) == "disabled" for entry in app.physical_entries)
    assert str(app.physical_apply_button["state"]) == "disabled"
    select(app, ("pv", "param", 1))
    assert app.physical_units["position"].get() == "Position (cm)"
    assert float(app.physical_vars["position"][0].get()) == 2
    select(app, ("world", None, None))
    assert "no placement" in app.physical_notice.get()
    assert app.physical_vars["name"].get() == ""


def test_new_placement_form_survives_queued_selection_event(editor):
    app, registry, world, child = editor
    app.populate_volume_tree(select=("world", None, None))
    app.new_physical_volume()
    app.physical_vars["name"].set("new_copy")
    app.root.update()
    assert app.physical_creating
    assert app.physical_vars["name"].get() == "new_copy"


def test_division_copies_are_listed(editor):
    app, registry, world, child = editor
    for axis in ("pX", "pY", "pZ"):
        setattr(world.solid, axis, gdml.Constant(f"world_{axis}", "100", registry))
    division = g4.DivisionVolume("divisions", child, world,
                                 g4.DivisionVolume.Axis.kXAxis, ndivisions=2, registry=registry)
    app.populate_volume_tree()
    select(app, ("pv", "divisions", 1))
    assert app.physical_vars["copy"].get() == "1"
    assert float(app.physical_vars["position"][0].get()) == pytest.approx(division.transforms[1][1][0])
    assert str(app.physical_apply_button["state"]) == "disabled"


def test_nested_replica_uses_outer_copy_transform(editor):
    app, registry, world, child = editor
    leaf = g4.LogicalVolume(g4.solid.Box("leaf_s", 2, 2, 2, registry),
                            "G4_AIR", "leaf", registry)
    g4.ReplicaVolume("inner", leaf, child, g4.ReplicaVolume.Axis.kYAxis, 2, 2, registry=registry)
    outer = g4.ReplicaVolume("outer", child, world, g4.ReplicaVolume.Axis.kXAxis, 3, 10, registry=registry)
    app.populate_volume_tree()
    select(app, ("pv", "outer", 1))
    assert float(app.physical_vars["position"][0].get()) == 0
    assert float(app.physical_vars["position"][1].get()) == 0
    assert len(outer.transforms) == 9


def test_placement_in_repeated_parent_is_listed_per_instance(editor):
    app, registry, world, child = editor
    parent = g4.LogicalVolume(g4.solid.Box("parent_s", 50, 50, 50, registry), "G4_AIR", "parent", registry)
    for name, x in (("parent_a", -20), ("parent_b", 20)):
        g4.PhysicalVolume([0, 0, 0], [x, 0, 0], parent, name, world, registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "inner", parent, registry)
    app.populate_volume_tree()
    copies = [app.volume_tree.item(iid)["values"][0] for iid, key in app.volume_rows.items()
              if key[:2] == ("pv", "inner")]
    assert copies == [0, 1]
    select(app, ("pv", "inner", 1))
    assert app.physical_vars["copy"].get() == "1"


def test_structure_tree_nests_daughters_and_shows_model_name(editor):
    app, registry, world, child = editor
    parent = g4.LogicalVolume(g4.solid.Box("parent_s", 50, 50, 50, registry), "G4_AIR", "parent", registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], parent, "outer", world, registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "inner", parent, registry)
    app.gdml_file = "/some/dir/model.gdml"
    app.populate_volume_tree()
    outer = next(iid for iid, key in app.volume_rows.items() if key == ("pv", "outer", None))
    inner = next(iid for iid, key in app.volume_rows.items() if key == ("pv", "inner", None))
    assert app.volume_tree.parent(inner) == outer
    assert app.model_file_var.get() == "Model: model.gdml"


def test_structure_menu_sends_hide_for_row_and_daughters(editor, tmp_path):
    import json

    app, registry, world, child = editor
    parent = g4.LogicalVolume(g4.solid.Box("parent_s", 50, 50, 50, registry), "G4_AIR", "parent", registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], parent, "outer", world, registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "inner", parent, registry)
    app.populate_volume_tree()
    app.viewer_temp_file = str(tmp_path / "view.gdml")
    app.viewer_process = type("Running", (), {"poll": lambda self: None})()
    select(app, ("pv", "outer", None))
    app.send_viewer_visibility("hide")
    app.send_viewer_visibility("show_all")
    lines = (tmp_path / "view.gdml.viewcmd").read_text().splitlines()
    assert json.loads(lines[0]) == {"action": "hide", "paths": [[["outer", 0]], [["outer", 0], ["inner", 0]]]}
    assert json.loads(lines[1]) == {"action": "show_all"}


def test_structure_menu_targets_only_selected_repeated_instance(editor, tmp_path):
    import json

    app, registry, world, child = editor
    parent = g4.LogicalVolume(g4.solid.Box("parent_s", 40, 40, 40, registry), "G4_AIR", "parent", registry)
    for name in ("left", "right"):
        g4.PhysicalVolume([0, 0, 0], [0, 0, 0], parent, name, world, registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "inner", parent, registry)
    app.populate_volume_tree()
    app.viewer_temp_file = str(tmp_path / "view.gdml")
    app.viewer_process = type("Running", (), {"poll": lambda self: None})()
    select(app, ("pv", "inner", 1))
    app.send_viewer_visibility("hide")
    command = json.loads((tmp_path / "view.gdml.viewcmd").read_text())
    assert command == {"action": "hide", "paths": [[["right", 0], ["inner", 0]]]}
    app.search_var.set("right")
    select(app, ("pv", "right", None))
    assert app.selected_placement_paths() == [(("right", 0),), (("right", 0), ("inner", 0))]


def test_right_panel_has_viewer_and_properties_tabs(editor):
    app, *_ = editor
    titles = [app.left_notebook.tab(tab, "text") for tab in app.left_notebook.tabs()]
    assert titles == ["VTK Viewer", "Volumes & Placements"]


def test_dragging_main_divider_resizes_panels_and_embedded_viewer(editor, monkeypatch):
    app, *_ = editor
    app.root.deiconify()
    app.viewer_embedded = True
    app.viewer_temp_file = "unused"
    app.viewer_process = type("Running", (), {"poll": lambda self: None})()
    commands = []
    monkeypatch.setattr(app, "_write_viewer_command", commands.append)
    app.left_notebook.select(app.viewer_tab)
    app.root.update()

    pane = app.left_notebook.master
    sash = pane.sashpos(0)
    left = pane.nametowidget(pane.panes()[0])
    left_width = left.winfo_width()
    right_width = app.left_notebook.winfo_width()
    assert pane.identify(sash + 7, 100) == 0
    pane.event_generate("<ButtonPress-1>", x=sash + 7, y=100)
    pane.event_generate("<B1-Motion>", x=sash + 107, y=100)
    pane.event_generate("<ButtonRelease-1>", x=sash + 107, y=100)
    app.root.update()
    assert pane.sashpos(0) >= sash + 90
    assert left.winfo_width() >= left_width + 90
    assert app.left_notebook.winfo_width() <= right_width - 90

    moved = pane.sashpos(0)
    pane.event_generate("<ButtonPress-1>", x=moved + 7, y=100)
    pane.event_generate("<B1-Motion>", x=moved - 43, y=100)
    pane.event_generate("<ButtonRelease-1>", x=moved - 43, y=100)
    app.root.update()
    assert pane.sashpos(0) <= moved - 45

    completed = tk.BooleanVar(value=False)
    app.root.after(150, lambda: completed.set(True))
    app.root.wait_variable(completed)
    assert commands[-1] == {
        "action": "resize",
        "width": max(app.viewer_host.winfo_width(), 50),
        "height": max(app.viewer_host.winfo_height(), 50),
    }
