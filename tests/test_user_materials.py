"""Tests for persistent user-defined material handling."""

import pytest

pytest.importorskip("tkinter")
try:
    from pyg4ometry import geant4 as g4
except (ImportError, OSError) as exc:
    pytest.skip(f"pyg4ometry.geant4 is unavailable: {exc}", allow_module_level=True)

import gdml_editor.gui as gui


def test_user_material_database_persists(tmp_path, monkeypatch):
    monkeypatch.setattr(gui.Path, "home", lambda: tmp_path)
    database = gui.UserMaterialDatabase()
    database.add_material("Water", {
        "type": "compound",
        "density": 1.0,
        "density_unit": "g/cm3",
        "composition": "H2O",
    })

    reloaded = gui.UserMaterialDatabase()
    assert reloaded.get_material("Water")["composition"] == "H2O"
    assert reloaded.list_materials() == ["Water"]


def test_user_material_ui_is_exposed():
    assert hasattr(gui, "UserMaterialDatabase")
    assert hasattr(gui, "MaterialDefinitionDialog")
    assert hasattr(gui, "MaterialManagementDialog")


def test_nist_material_list_available():
    """pyg4ometry NIST material list should be available and contain common entries."""
    mats = list(g4.getNistMaterialList())
    assert "G4_AIR" in mats


def test_compound_formula_parser_supports_parentheses():
    assert gui._parse_compound_formula("Ca3(PO4)2") == {"Ca": 3, "P": 2, "O": 8}
    assert gui._parse_compound_formula("H2O") == {"H": 2, "O": 1}
    assert gui._parse_compound_formula("PbF2") == {"Pb": 1, "F": 2}
    assert gui._parse_compound_formula("(H)") is not None
    assert gui._parse_compound_formula("H2O)") is None


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("Water", {
            "type": "compound",
            "density": 1.0,
            "density_unit": "g/cm3",
            "composition": "H2O",
            "state": "liquid",
        }),
        ("StainlessSteel", {
            "type": "mixture",
            "density": 8.0,
            "density_unit": "g/cm3",
            "composition": [
                {"element": "Fe", "fraction": 0.68},
                {"element": "Cr", "fraction": 0.17},
                {"element": "Ni", "fraction": 0.12},
                {"element": "Mo", "fraction": 0.03},
            ],
            "state": "solid",
        }),
    ],
)
def test_create_user_material_and_apply_to_volume(tmp_path, monkeypatch, name, data):
    try:
        import tkinter as tk
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    monkeypatch.setattr(gui.Path, "home", lambda: tmp_path)
    try:
        registry = g4.Registry()
        world = g4.LogicalVolume(
            g4.solid.Box("world_s", 100, 100, 100, registry),
            "G4_AIR",
            "world",
            registry,
        )
        child = g4.LogicalVolume(
            g4.solid.Box("child_s", 20, 20, 20, registry),
            "G4_AIR",
            "child",
            registry,
        )
        g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "child_pv", world, registry)
        registry.setWorld(world)

        app = gui.GDMLEditorApp(root)
        app.registry = registry
        app.world_lv = world
        app.populate_volume_tree()
        app.volume_tree.selection_set(
            next(iid for iid, key in app.volume_rows.items() if key == ("pv", "child_pv", None))
        )
        app.on_volume_select(None)

        app.user_material_db.add_material(name, data)
        mat = app._ensure_material_in_registry(name)
        assert mat.name == name
        assert mat in registry.materialDict.values()

        app.volume_material_var.set(name)
        app.apply_selected_material()
        assert child.material is mat
        assert app.modified
        assert registry.materialUsageCount[name] >= 1
    finally:
        root.destroy()
