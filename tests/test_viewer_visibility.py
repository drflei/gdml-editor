"""Tests for viewer-only placement visibility."""

import os

import pytest

pytest.importorskip("tkinter")
try:
    import pyg4ometry
    import vtk
except (ImportError, OSError) as exc:
    pytest.skip(f"pyg4ometry is unavailable: {exc}", allow_module_level=True)

from gdml_editor.run_vtkviewer import PlacementVisibility, clear_viewer_geometry


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="VTK rendering needs an X display")
def test_pick_hide_restore_and_rebuild():
    g4 = pyg4ometry.geant4
    registry = g4.Registry()
    world = g4.LogicalVolume(g4.solid.Box("world_s", 100, 100, 100, registry),
                             "G4_AIR", "world", registry)
    child = g4.LogicalVolume(g4.solid.Box("child_s", 20, 20, 20, registry),
                             "G4_AIR", "child", registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "child_pv", world, registry)
    registry.setWorld(world)
    viewer = pyg4ometry.visualisation.VtkViewer(size=(400, 400))
    viewer.renWin.SetOffScreenRendering(1)
    try:
        visibility = PlacementVisibility(viewer)
        viewer.addLogicalVolume(world)
        viewer.ren.ResetCamera()
        viewer.renWin.Render()
        actor = next(a for a in viewer.actors if getattr(a, "name", "") == "child_pv_actor")
        props = visibility.placement_props[("placement", "child_pv_actor")]
        assert len(props) >= 4
        assert len(visibility.section_props) == 3
        clip_plane = vtk.vtkPlane()
        actor.GetMapper().AddClippingPlane(clip_plane)

        assert visibility.hide_at(200, 200)
        assert not actor.GetVisibility()
        assert all(not prop.GetVisibility() for prop in props)
        assert world.daughterVolumes[0].logicalVolume is child
        visibility.toggle_sections()
        visibility.toggle_sections()
        assert all(not prop.GetVisibility() for prop in props)
        visibility.toggle_sections()
        assert visibility.undo()
        assert actor.GetVisibility()
        assert all(not prop.GetVisibility() for prop in visibility.section_props)
        visibility.toggle_sections()
        assert all(prop.GetVisibility() for prop in props)
        assert actor.GetMapper().GetClippingPlanes().GetNumberOfItems() == 1

        assert visibility.hide_at(200, 200)
        visibility.toggle_sections()
        clear_viewer_geometry(viewer)
        visibility.clear_scene()
        assert not viewer.localmeshes
        viewer.addLogicalVolume(world)
        visibility.apply()
        rebuilt = next(a for a in viewer.actors if getattr(a, "name", "") == "child_pv_actor")
        assert not rebuilt.GetVisibility()
        assert all(not prop.GetVisibility() for prop in
                   visibility.placement_props[("placement", "child_pv_actor")])
        assert visibility.show_all()
        assert rebuilt.GetVisibility()
        assert all(not prop.GetVisibility() for prop in visibility.section_props)
        visibility.toggle_sections()
        assert all(prop.GetVisibility() for prop in visibility.section_props)
        assert not visibility.undo()
    finally:
        viewer.renWin.Finalize()


def test_placement_name_groups_repeated_instances():
    class Actor:
        def __init__(self, name):
            self.name = name
            self.visible = True

        def SetVisibility(self, value):
            self.visible = bool(value)

    class Viewer:
        actors = [Actor("repeated_actor"), Actor("repeated_actor"), Actor("other_actor")]
        def addMesh(self, *args, **kwargs):
            pass

    viewer = Viewer()
    visibility = PlacementVisibility(viewer)
    key = visibility.actor_key(viewer.actors[0])
    visibility.hidden.add(key)
    visibility.history.append(key)
    visibility.apply()
    assert [a.visible for a in viewer.actors] == [False, False, True]
    assert visibility.undo()
    assert [a.visible for a in viewer.actors] == [True, True, True]
