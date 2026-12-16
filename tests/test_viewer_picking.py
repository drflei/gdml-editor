"""Tests for right-click volume identification in the VTK viewer."""

import os

import pytest

try:
    import pyg4ometry
except (ImportError, OSError) as exc:
    pytest.skip(f"pyg4ometry is unavailable: {exc}", allow_module_level=True)

from gdml_editor.run_vtkviewer import PlacementVisibility, VolumeNameDisplay, clear_viewer_geometry


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="VTK rendering needs an X display")
def test_right_click_identifies_visible_volume_and_preserves_zoom():
    g4 = pyg4ometry.geant4
    registry = g4.Registry()
    world = g4.LogicalVolume(g4.solid.Box("world_s", 100, 100, 100, registry),
                             "G4_AIR", "world", registry)
    child = g4.LogicalVolume(g4.solid.Box("child_s", 20, 20, 20, registry),
                             "G4_AIR", "child_lv", registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "child_pv", world, registry)
    registry.setWorld(world)
    viewer = pyg4ometry.visualisation.VtkViewer(size=(400, 400))
    viewer.renWin.SetOffScreenRendering(1)
    try:
        visibility = PlacementVisibility(viewer)
        viewer.addLogicalVolume(world)
        display = VolumeNameDisplay(viewer, visibility, world)
        viewer.ren.ResetCamera()
        viewer.renWin.Render()
        viewer.iren.Initialize()

        def event(name, x, y):
            viewer.iren.SetEventPosition(x, y)
            viewer.iren.InvokeEvent(name)

        event("RightButtonPressEvent", 200, 200)
        event("RightButtonReleaseEvent", 200, 200)
        assert display.label.GetInput() == "Logical volume: child_lv | Placement: child_pv"

        distance = viewer.ren.GetActiveCamera().GetDistance()
        event("RightButtonPressEvent", 200, 200)
        event("MouseMoveEvent", 200, 230)
        event("RightButtonReleaseEvent", 200, 230)
        assert viewer.ren.GetActiveCamera().GetDistance() != pytest.approx(distance)
        assert display.label.GetInput() == "Logical volume: child_lv | Placement: child_pv"

        event("RightButtonPressEvent", 200, 200)
        event("MouseMoveEvent", 200, 230)
        event("MouseMoveEvent", 200, 200)
        event("RightButtonReleaseEvent", 200, 200)
        assert display.label.GetInput() == "Logical volume: child_lv | Placement: child_pv"

        event("RightButtonPressEvent", 0, 0)
        event("RightButtonReleaseEvent", 0, 0)
        assert not display.label.GetInput()

        viewer.ren.ResetCamera()
        viewer.renWin.Render()
        assert visibility.hide_at(200, 200)
        event("RightButtonPressEvent", 200, 200)
        event("RightButtonReleaseEvent", 200, 200)
        assert "child_lv" not in display.label.GetInput()

        new_registry = g4.Registry()
        new_world = g4.LogicalVolume(g4.solid.Box("world_s", 100, 100, 100, new_registry),
                                     "G4_AIR", "new_world", new_registry)
        new_child = g4.LogicalVolume(g4.solid.Box("child_s", 20, 20, 20, new_registry),
                                     "G4_AIR", "new_child_lv", new_registry)
        g4.PhysicalVolume([0, 0, 0], [0, 0, 0], new_child, "child_pv", new_world, new_registry)
        new_registry.setWorld(new_world)
        clear_viewer_geometry(viewer)
        visibility.clear_scene()
        viewer.addLogicalVolume(new_world)
        visibility.show_all()
        display.set_world(new_world)
        assert not display.label.GetInput()
        viewer.ren.ResetCamera()
        viewer.renWin.Render()
        event("RightButtonPressEvent", 200, 200)
        event("RightButtonReleaseEvent", 200, 200)
        assert display.label.GetInput() == "Logical volume: new_child_lv | Placement: child_pv"
    finally:
        viewer.renWin.Finalize()
