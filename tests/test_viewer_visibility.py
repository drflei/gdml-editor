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
        props = visibility.placement_props[(("child_pv", 0),)]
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
                   visibility.placement_props[(("child_pv", 0),)])
        assert visibility.show_all()
        assert rebuilt.GetVisibility()
        assert all(not prop.GetVisibility() for prop in visibility.section_props)
        visibility.toggle_sections()
        assert all(prop.GetVisibility() for prop in visibility.section_props)
        assert not visibility.undo()
    finally:
        viewer.renWin.Finalize()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="VTK rendering needs an X display")
def test_repeated_placement_instances_are_independent_after_rebuild(tmp_path):
    g4 = pyg4ometry.geant4
    registry = g4.Registry()
    world = g4.LogicalVolume(g4.solid.Box("world_s", 100, 100, 100, registry),
                             "G4_AIR", "world", registry)
    parent = g4.LogicalVolume(g4.solid.Box("parent_s", 30, 30, 30, registry),
                              "G4_AIR", "parent", registry)
    child = g4.LogicalVolume(g4.solid.Box("child_s", 10, 10, 10, registry),
                             "G4_AIR", "child", registry)
    for name, x in (("left", -20), ("right", 20)):
        g4.PhysicalVolume([0, 0, 0], [x, 0, 0], parent, name, world, registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "inner", parent, registry)
    registry.setWorld(world)
    path = tmp_path / "geometry.gdml"
    writer = pyg4ometry.gdml.Writer()
    writer.addDetector(registry)
    writer.write(str(path))
    world = pyg4ometry.gdml.Reader(str(path)).getRegistry().getWorldVolume()
    viewer = pyg4ometry.visualisation.VtkViewer()
    viewer.renWin.SetOffScreenRendering(1)
    try:
        visibility = PlacementVisibility(viewer)
        viewer.addLogicalVolume(world)
        actors = [actor for actor in viewer.actors if getattr(actor, "name", "") == "inner_actor"]
        keys = [visibility.actor_key(actor) for actor in actors]
        assert keys == [(("left", 0), ("inner", 0)), (("right", 0), ("inner", 0))]
        visibility.pick_at = lambda x, y: actors[0]
        assert visibility.hide_at(0, 0)
        assert [bool(actor.GetVisibility()) for actor in actors] == [False, True]
        assert all(not prop.GetVisibility() for prop in visibility.placement_props[keys[0]])
        assert all(prop.GetVisibility() for prop in visibility.placement_props[keys[1]])
        clear_viewer_geometry(viewer)
        visibility.clear_scene()
        viewer.addLogicalVolume(world)
        visibility.apply()
        actors = [actor for actor in viewer.actors if getattr(actor, "name", "") == "inner_actor"]
        assert [bool(actor.GetVisibility()) for actor in actors] == [False, True]
        assert visibility.undo()
        assert all(actor.GetVisibility() for actor in actors)
    finally:
        viewer.renWin.Finalize()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="VTK rendering needs an X display")
def test_replica_copies_are_independently_visible():
    g4 = pyg4ometry.geant4
    registry = g4.Registry()
    world = g4.LogicalVolume(g4.solid.Box("world_s", 100, 100, 100, registry),
                             "G4_AIR", "world", registry)
    child = g4.LogicalVolume(g4.solid.Box("child_s", 10, 10, 10, registry),
                             "G4_AIR", "child", registry)
    g4.ReplicaVolume("replicas", child, world, g4.ReplicaVolume.Axis.kXAxis,
                     3, 10, registry=registry)
    registry.setWorld(world)
    viewer = pyg4ometry.visualisation.VtkViewer()
    viewer.renWin.SetOffScreenRendering(1)
    try:
        visibility = PlacementVisibility(viewer)
        viewer.addLogicalVolume(world)
        actors = [actor for actor in viewer.actors if getattr(actor, "name", "") == "replicas_actor"]
        assert [visibility.actor_key(actor) for actor in actors] == [
            (("replicas", 0),), (("replicas", 1),), (("replicas", 2),)
        ]
        visibility.hide_key((("replicas", 1),))
        assert [bool(actor.GetVisibility()) for actor in actors] == [True, False, True]
        visibility.show_key((("replicas", 1),))
        assert all(actor.GetVisibility() for actor in actors)
    finally:
        viewer.renWin.Finalize()
