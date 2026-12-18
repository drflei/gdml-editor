"""Tests for creating and saving an untitled world-only geometry."""

import math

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


@pytest.mark.parametrize("binary", [False, True])
@pytest.mark.parametrize("center", [True, False])
def test_insert_stl_round_trip(app, tmp_path, binary, center):
    import vtk

    source = vtk.vtkCubeSource()
    source.SetCenter(4, -3, 2)
    writer = vtk.vtkSTLWriter()
    writer.SetInputConnection(source.GetOutputPort())
    path = tmp_path / "cube.stl"
    writer.SetFileName(str(path))
    if binary:
        writer.SetFileTypeToBinary()
    else:
        writer.SetFileTypeToASCII()
    assert writer.Write()
    if binary:
        contents = path.read_bytes()
        path.write_bytes(b"solid" + contents[5:])

    app.new_gdml()
    dialog = gui.InsertVolumeDialog(app.root, app.registry, app.world_lv)
    dialog.shape_type.set("STL File")
    dialog.update_parameters_ui()
    assert dialog.param_vars["center_stl"].get()
    dialog.param_vars["center_stl"].set(center)
    dialog.param_vars["stl_file"].set(str(path))
    dialog.length_unit_var.set("cm")
    dialog.material_var.set("G4_Al")
    dialog.pos_x.set("2")
    dialog.rot_z.set("90")
    dialog.insert_volume()
    assert dialog.result is not None
    pv = app.registry.physicalVolumeDict["new_volume_pv"]
    assert pv.position.eval()[0] == pytest.approx(20)
    assert pv.rotation.eval()[2] == pytest.approx(1.57079632679)
    assert pv.logicalVolume.material.name == "G4_Al"
    expected = [[-5, -5, -5], [5, 5, 5]] if center else [[35, -35, 15], [45, -25, 25]]
    for bound, wanted in zip(pv.logicalVolume.extent(True), expected):
        assert bound == pytest.approx(wanted)
    output = tmp_path / "stl.gdml"
    gdml_writer = gdml.Writer()
    gdml_writer.addDetector(app.registry)
    gdml_writer.write(str(output))
    loaded = gdml.Reader(str(output)).getRegistry()
    assert loaded.logicalVolumeDict["new_volume"].solid.type == "TessellatedSolid"
    for bound, wanted in zip(loaded.logicalVolumeDict["new_volume"].extent(True), expected):
        assert bound == pytest.approx(wanted)
    assert loaded.physicalVolumeDict["new_volume_pv"].position.eval() == pytest.approx([20, 0, 0])
    assert loaded.physicalVolumeDict["new_volume_pv"].rotation.eval()[2] == pytest.approx(math.pi / 2)


def _write_step(path, assembly=False, multiple=False):
    import pyg4ometry

    oce = pyg4ometry.pyoce
    application = oce.XCAFApp.XCAFApp_Application.GetApplication()
    doc = application.NewDocument(oce.TCollection.TCollection_ExtendedString("MDTV-CAF"))
    tool = oce.XCAFDoc.XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    shape = oce.BRepPrimAPI.BRepPrimAPI_MakeBox(10., 20., 30.).Shape()
    part = tool.AddShape(shape, False, True)
    if assembly:
        root = tool.NewShape()
        tool.AddComponent(root, part, oce.TopLoc.TopLoc_Location())
        transform = oce.gp.gp_Trsf()
        transform.SetTranslationPart(oce.gp.gp_Vec(40., 0., 0.))
        tool.AddComponent(root, part, oce.TopLoc.TopLoc_Location(transform))
        tool.UpdateAssemblies()
    if multiple:
        tool.AddShape(oce.BRepPrimAPI.BRepPrimAPI_MakeBox(2., 3., 4.).Shape(), False, True)
    writer = oce.STEPCAFControl.STEPCAFControl_Writer()
    writer.Transfer(doc)
    writer.WriteFile(str(path))


@pytest.mark.parametrize("flat,assembly", [(True, False), (False, False), (True, True), (False, True)])
def test_insert_step_round_trip(app, tmp_path, flat, assembly, monkeypatch):
    path = tmp_path / "model.step"
    _write_step(path, assembly)
    app.new_gdml()
    dialog = gui.InsertVolumeDialog(app.root, app.registry, app.world_lv)
    dialog.shape_type.set("STEP File")
    dialog.update_parameters_ui()
    dialog.param_vars["step_file"].set(str(path))
    dialog.param_vars["use_flat"].set(flat)
    dialog.material_var.set("G4_Al")
    errors = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    dialog.insert_volume()
    assert dialog.result is not None, errors
    volume = app.registry.logicalVolumeDict["new_volume"]
    assert volume.material.name == "G4_Al"
    assert bool(volume.daughterVolumes) != flat
    if assembly and flat:
        assert volume.extent(True)[1][0] == pytest.approx(50)
    if assembly and not flat:
        assert len(volume.daughterVolumes) == 2
        assert sorted(pv.position.eval()[0] for pv in volume.daughterVolumes) == pytest.approx([0, 40])
        assert all(pv.logicalVolume.material.name == "G4_Al" for pv in volume.daughterVolumes)
    output = tmp_path / "step.gdml"
    writer = gdml.Writer()
    writer.addDetector(app.registry)
    writer.write(str(output))
    loaded = gdml.Reader(str(output)).getRegistry()
    assert "new_volume" in loaded.logicalVolumeDict


def test_failed_import_leaves_registry_unchanged(app, tmp_path, monkeypatch):
    app.new_gdml()
    path = tmp_path / "invalid.stl"
    path.write_text("not an STL")
    dialog = gui.InsertVolumeDialog(app.root, app.registry, app.world_lv)
    dialog.shape_type.set("STL File")
    dialog.update_parameters_ui()
    dialog.param_vars["stl_file"].set(str(path))
    dialog.material_var.set("G4_Al")
    errors = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    before = {name: dict(getattr(app.registry, name)) for name in
              ("solidDict", "logicalVolumeDict", "physicalVolumeDict", "materialDict", "defineDict")}
    dialog.insert_volume()
    assert errors and dialog.result is None
    for name, saved in before.items():
        assert getattr(app.registry, name) == saved
    assert not app.world_lv.daughterVolumes
    dialog.dialog.destroy()


def test_repeated_step_import_preserves_both_hierarchies(app, tmp_path):
    path = tmp_path / "model.step"
    _write_step(path, assembly=True)
    app.new_gdml()
    for name in ("first", "second"):
        dialog = gui.InsertVolumeDialog(app.root, app.registry, app.world_lv)
        dialog.name_var.set(name)
        dialog.shape_type.set("STEP File")
        dialog.update_parameters_ui()
        dialog.param_vars["step_file"].set(str(path))
        dialog.material_var.set("G4_Al")
        dialog.insert_volume()
        assert dialog.result is not None
    output = tmp_path / "repeated.gdml"
    writer = gdml.Writer()
    writer.addDetector(app.registry)
    writer.write(str(output))
    reloaded = gdml.Reader(str(output)).getRegistry()
    assert len(reloaded.getWorldVolume().daughterVolumes) == 2
    for name in ("first", "second"):
        root = reloaded.logicalVolumeDict[name]
        assert sorted(pv.position.eval()[0] for pv in root.daughterVolumes) == pytest.approx([0, 40])
        assert all(pv.logicalVolume.material.name == "G4_Al" for pv in root.daughterVolumes)


def test_failed_placement_rolls_back_import(app, tmp_path, monkeypatch):
    path = tmp_path / "model.step"
    _write_step(path)
    app.new_gdml()
    before = {name: dict(getattr(app.registry, name)) for name in
              ("solidDict", "logicalVolumeDict", "physicalVolumeDict", "materialDict", "defineDict")}
    dialog = gui.InsertVolumeDialog(app.root, app.registry, app.world_lv)
    dialog.shape_type.set("STEP File")
    dialog.update_parameters_ui()
    dialog.param_vars["step_file"].set(str(path))
    dialog.param_vars["use_flat"].set(True)
    dialog.material_var.set("G4_Al")
    make_placement = g4.PhysicalVolume

    def fail_after_placement(*args, **kwargs):
        make_placement(*args, **kwargs)
        raise ValueError("placement failure")

    monkeypatch.setattr(g4, "PhysicalVolume", fail_after_placement)
    errors = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    dialog.insert_volume()
    assert errors and "placement failure" in errors[0][1] and dialog.result is None
    for name, saved in before.items():
        assert getattr(app.registry, name) == saved
    assert not app.world_lv.daughterVolumes
    dialog.dialog.destroy()


@pytest.mark.parametrize("flat", [True, False])
def test_step_multiple_free_shapes(app, tmp_path, flat):
    path = tmp_path / "multiple.step"
    _write_step(path, multiple=True)
    app.new_gdml()
    dialog = gui.InsertVolumeDialog(app.root, app.registry, app.world_lv)
    dialog.shape_type.set("STEP File")
    dialog.update_parameters_ui()
    dialog.param_vars["step_file"].set(str(path))
    dialog.param_vars["use_flat"].set(flat)
    dialog.material_var.set("G4_Al")
    dialog.insert_volume()
    assert dialog.result is not None
    volume = app.registry.logicalVolumeDict["new_volume"]
    if not flat:
        assert len(volume.daughterVolumes) == 2
        assert sorted(pv.logicalVolume.extent(True)[1][0] for pv in volume.daughterVolumes) == pytest.approx([2, 10])
    writer = gdml.Writer()
    writer.addDetector(app.registry)
    output = tmp_path / "multiple.gdml"
    writer.write(str(output))
    assert "new_volume" in gdml.Reader(str(output)).getRegistry().logicalVolumeDict
