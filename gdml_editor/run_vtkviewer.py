#!/usr/bin/env python3
"""Wrapper to run pyg4ometry VtkViewer with support for multiple geometry formats.

SUPPORTED FORMATS:
  - GDML (.gdml)           Geant4 Markup Language
  - STL (.stl)             Stereolithography (tessellated meshes)
  - STEP (.step, .stp)     CAD format via OpenCASCADE
  - FLUKA (.inp)           FLUKA geometry input
  
FEATURES:
  - Multi-format geometry loading
  - Interactive 3D visualization
  - Material editing (GDML only)
  - Volume/material listing
  - Hide and restore placements interactively

USAGE:
    python -m gdml_editor.run_vtkviewer <geometry_file> [options]
    # or (from repo root):
    python gdml_editor/run_vtkviewer.py <geometry_file> [options]
  
OPTIONS:
  --list-volumes          List all logical volumes and their materials
  --list-materials        List all materials in the registry
  --change-material VOLUME MATERIAL   Change material of a logical volume (GDML only)
  --flat                  Use flat tessellated solid for STEP files (instead of hierarchy)
  
EXAMPLES:
  # View GDML file
    python -m gdml_editor.run_vtkviewer HEPI-PbF2.gdml
  
  # View STL file
    python -m gdml_editor.run_vtkviewer model.stl
  
  # View STEP file with hierarchy
    python -m gdml_editor.run_vtkviewer assembly.step
  
  # View STEP file as single tessellated solid
    python -m gdml_editor.run_vtkviewer assembly.step --flat
  
  # View FLUKA geometry
    python -m gdml_editor.run_vtkviewer detector.inp
  
  # List volumes and change materials (GDML)
    python -m gdml_editor.run_vtkviewer HEPI-PbF2.gdml --list-volumes
    python -m gdml_editor.run_vtkviewer HEPI-PbF2.gdml --change-material lv_radiator G4_WATER
"""

import sys
import os
import argparse
from collections import deque

# FIX: Clear any cached VtkViewer modules that cause the frozen runpy warning
# This must happen before any pyg4ometry imports
modules_to_clear = [k for k in sys.modules.keys() if 'VtkViewer' in k]
for mod in modules_to_clear:
    del sys.modules[mod]

# pyg4ometry optionally imports ROOT, which with VTK >= 9.6 prevents the X11
# render window from being created ("Could not find a decent config").
# The viewer does not use ROOT, so make that optional import fail cleanly.
sys.modules.setdefault('ROOT', None)

def load_geometry(file_path, use_flat=False):
    """Load geometry from various formats.
    
    Args:
        file_path: Path to geometry file
        use_flat: For STEP files, use flat tessellated solid instead of hierarchy
        
    Returns:
        (registry, world_lv, format_type) tuple
    """
    import pyg4ometry
    
    # Determine file format by extension
    ext = os.path.splitext(file_path)[1].lower()
    
    if ext == '.gdml':
        print(f"Loading GDML: {file_path}")
        reader = pyg4ometry.gdml.Reader(file_path)
        reg = reader.getRegistry()
        world_lv = reg.getWorldVolume()
        return reg, world_lv, 'gdml'
    
    elif ext == '.stl':
        print(f"Loading STL: {file_path}")
        # Create a registry for the STL mesh
        reg = pyg4ometry.geant4.Registry()
        
        # Read STL and convert to tessellated solid
        reader = pyg4ometry.stl.Reader(file_path, registry=reg)
        mesh_solid = reader.getSolid()
        
        # Create materials
        world_material = pyg4ometry.geant4.Material(name="G4_AIR", registry=reg)
        mesh_material = pyg4ometry.geant4.Material(name="G4_Al", registry=reg)
        
        # Create logical volume for the STL mesh
        mesh_lv = pyg4ometry.geant4.LogicalVolume(
            mesh_solid, mesh_material, "stl_lv", reg
        )
        
        # Create world volume to contain the STL mesh
        world_solid = pyg4ometry.geant4.solid.Box(
            "world_solid", 5000, 5000, 5000, reg, lunit="mm"
        )
        world_lv = pyg4ometry.geant4.LogicalVolume(
            world_solid, world_material, "world_lv", reg
        )
        
        # Place STL mesh in world
        pyg4ometry.geant4.PhysicalVolume(
            [0, 0, 0], [0, 0, 0], mesh_lv, "stl_pv", world_lv, reg
        )
        reg.setWorld(world_lv)
        
        return reg, world_lv, 'stl'
    
    elif ext in ['.step', '.stp']:
        print(f"Loading STEP: {file_path}")
        # Use pyoce to read STEP file
        reader = pyg4ometry.pyoce.Reader(file_path)
        
        # Get first free shape
        free_shapes = reader.freeShapes()
        if free_shapes.Size() < 1:
            raise RuntimeError("No free shapes found in STEP file")
        
        label = free_shapes.Value(1)
        shape_name = pyg4ometry.pyoce.pythonHelpers.get_TDataStd_Name_From_Label(label)
        if not shape_name:
            shape_name = "step_shape"
        
        top_shape = reader.shapeTool.GetShape(label)
        
        # Create registry and materials
        reg = pyg4ometry.geant4.Registry()
        world_material = pyg4ometry.geant4.Material(name="G4_AIR", registry=reg)
        cad_material = pyg4ometry.geant4.Material(name="G4_Al", registry=reg)
        
        if not use_flat:
            # Try hierarchy mode first
            print("  Converting with hierarchy preservation...")
            try:
                result = pyg4ometry.convert.oce2Geant4(
                    shapeTool=reader.shapeTool,
                    shapeName=shape_name,
                    materialMap={shape_name: cad_material},
                    meshQualityMap={},
                    oceName=False,
                )
                
                if hasattr(result, 'getWorldVolume'):
                    reg = result
                    world_lv = reg.getWorldVolume()
                    print("  ✓ Hierarchy conversion successful")
                    return reg, world_lv, 'step'
                else:
                    print("  Warning: Unexpected return type, falling back to flat mode")
                    use_flat = True
            except Exception as e:
                print(f"  Warning: Hierarchy mode failed ({type(e).__name__}), using flat mode")
                use_flat = True
        
        if use_flat:
            print("  Converting to single tessellated solid...")
            cad_solid = pyg4ometry.convert.oceShape_Geant4_Tessellated(
                name="step_solid",
                shape=top_shape,
                greg=reg,
                linDef=0.5,
                angDef=0.5,
            )
            cad_lv = pyg4ometry.geant4.LogicalVolume(
                cad_solid, cad_material, "step_lv", reg
            )
            
            # Create world volume
            world_solid = pyg4ometry.geant4.solid.Box(
                "world_solid", 5000, 5000, 5000, reg, lunit="mm"
            )
            world_lv = pyg4ometry.geant4.LogicalVolume(
                world_solid, world_material, "world_lv", reg
            )
            pyg4ometry.geant4.PhysicalVolume(
                [0, 0, 0], [0, 0, 0], cad_lv, "step_pv", world_lv, reg
            )
            reg.setWorld(world_lv)
            print("  ✓ Flat conversion successful")
        
        return reg, world_lv, 'step'
    
    elif ext == '.inp':
        print(f"Loading FLUKA: {file_path}")
        # Read FLUKA input file
        reader = pyg4ometry.fluka.Reader(file_path)
        fluka_reg = reader.flukaregistry
        
        # Convert to Geant4 registry
        reg = pyg4ometry.geant4.Registry()
        
        # Convert FLUKA geometry to Geant4
        # This creates logical volumes from FLUKA regions
        geant4_reg = fluka_reg.makeGeant4Registry(reg)
        world_lv = geant4_reg.getWorldVolume()
        
        return geant4_reg, world_lv, 'fluka'
    
    else:
        raise ValueError(f"Unsupported file format: {ext}\n"
                        f"Supported: .gdml, .stl, .step, .stp, .inp")


def list_volumes(reg):
    """List all logical volumes and their materials."""
    print("\nLogical Volumes:")
    print("-" * 80)
    print(f"{'Volume Name':<40} {'Material':<30}")
    print("-" * 80)
    for name, lv in reg.logicalVolumeDict.items():
        if hasattr(lv, 'material'):
            mat_name = lv.material.name if hasattr(lv.material, 'name') else str(lv.material)
        else:
            mat_name = "(Assembly - no material)"
        print(f"{name:<40} {mat_name:<30}")
    print("-" * 80)


def list_materials(reg):
    """List all materials in the registry."""
    print("\nMaterials:")
    print("-" * 80)
    for name, mat in reg.materialDict.items():
        print(f"  {name}")
    print("-" * 80)


def change_material(reg, volume_name, material_name):
    """Change the material of a logical volume."""
    # Find the logical volume
    if volume_name not in reg.logicalVolumeDict:
        print(f"Error: Volume '{volume_name}' not found")
        print("\nAvailable volumes:")
        for name in reg.logicalVolumeDict.keys():
            print(f"  {name}")
        return False
    
    lv = reg.logicalVolumeDict[volume_name]
    
    # Check if it's an assembly (no material)
    if not hasattr(lv, 'material'):
        print(f"Error: '{volume_name}' is an assembly volume and has no material")
        return False
    
    # Find or create the material
    if material_name not in reg.materialDict:
        # Try to create as a NIST material
        try:
            import pyg4ometry
            # Use pyg4ometry's NIST material database
            new_material = pyg4ometry.geant4.nist_material_2geant4Material(
                material_name, reg
            )
            print(f"Created NIST material: {material_name}")
        except Exception as e:
            print(f"Error: Material '{material_name}' not found and cannot create as NIST material")
            print(f"Error details: {e}")
            print("\nAvailable materials:")
            for name in reg.materialDict.keys():
                print(f"  {name}")
            return False
    
    # Change the material
    old_material = lv.material.name if hasattr(lv.material, 'name') else str(lv.material)
    lv.material = reg.materialDict[material_name]
    print(f"✓ Changed material of '{volume_name}' from '{old_material}' to '{material_name}'")
    return True



    """List all logical volumes and their materials."""
    print("\nLogical Volumes:")
    print("-" * 80)
    print(f"{'Volume Name':<40} {'Material':<30}")
    print("-" * 80)
    for name, lv in reg.logicalVolumeDict.items():
        if hasattr(lv, 'material'):
            mat_name = lv.material.name if hasattr(lv.material, 'name') else str(lv.material)
        else:
            mat_name = "(Assembly - no material)"
        print(f"{name:<40} {mat_name:<30}")
    print("-" * 80)


def list_materials(reg):
    """List all materials in the registry."""
    print("\nMaterials:")
    print("-" * 80)
    for name, mat in reg.materialDict.items():
        print(f"  {name}")
    print("-" * 80)


def change_material(reg, volume_name, material_name):
    """Change the material of a logical volume."""
    # Find the logical volume
    if volume_name not in reg.logicalVolumeDict:
        print(f"Error: Volume '{volume_name}' not found")
        print("\nAvailable volumes:")
        for name in reg.logicalVolumeDict.keys():
            print(f"  {name}")
        return False
    
    lv = reg.logicalVolumeDict[volume_name]
    
    # Check if it's an assembly (no material)
    if not hasattr(lv, 'material'):
        print(f"Error: '{volume_name}' is an assembly volume and has no material")
        return False
    
    # Find or create the material
    if material_name not in reg.materialDict:
        # Try to create as a NIST material
        try:
            import pyg4ometry
            # Use pyg4ometry's NIST material database
            new_material = pyg4ometry.geant4.nist_material_2geant4Material(
                material_name, reg
            )
            print(f"Created NIST material: {material_name}")
        except Exception as e:
            print(f"Error: Material '{material_name}' not found and cannot create as NIST material")
            print(f"Error details: {e}")
            print("\nAvailable materials:")
            for name in reg.materialDict.keys():
                print(f"  {name}")
            return False
    
    # Change the material
    old_material = lv.material.name if hasattr(lv.material, 'name') else str(lv.material)
    lv.material = reg.materialDict[material_name]
    print(f"✓ Changed material of '{volume_name}' from '{old_material}' to '{material_name}'")
    return True


class PlacementVisibility:
    """Track viewer-only visibility by physical placement instance path."""

    def __init__(self, viewer):
        self.viewer = viewer
        self.hidden = set()
        self.history = []
        self.placement_props = {}
        self.actor_keys = {}
        self.pending_paths = {}
        self.section_props = set()
        self.sections_visible = True
        add_mesh = viewer.addMesh
        add_logical_volume = viewer.addLogicalVolume

        def tracked_add_logical_volume(logical, *args, **kwargs):
            self.pending_paths.clear()

            def visit(volume, path):
                for pv in volume.daughterVolumes:
                    child = pv.logicalVolume
                    visible = viewer.getVisOptions(pv).visible
                    if pv.type == "placement":
                        child_path = path + ((pv.name, 0),)
                        if visible and child.type != "assembly" and child.mesh is not None:
                            self.pending_paths.setdefault(pv.name, deque()).append(child_path)
                        visit(child, child_path)
                    elif visible and pv.type in ("replica", "division", "parametrised"):
                        for index, _ in enumerate(zip(pv.meshes, pv.transforms)):
                            self.pending_paths.setdefault(pv.name, deque()).append(path + ((pv.name, index),))

            visit(logical, ())
            return add_logical_volume(logical, *args, **kwargs)

        def tracked_add_mesh(pv_name, *args, **kwargs):
            props = viewer.ren.GetViewProps()
            before = props.GetNumberOfItems()
            actor_count = len(viewer.actors)
            result = add_mesh(pv_name, *args, **kwargs)
            created = [props.GetItemAsObject(i) for i in range(before, props.GetNumberOfItems())]
            if kwargs.get("overlap", False):
                return result
            paths = self.pending_paths.get(pv_name, [])
            if not paths:
                raise ValueError(f"No instance path for rendered placement '{pv_name}'")
            key = paths.popleft()
            self.placement_props.setdefault(key, []).extend(created)
            for actor in viewer.actors[actor_count:]:
                self.actor_keys[actor] = key
            for prop in created:
                mapper = prop.GetMapper() if hasattr(prop, "GetMapper") else None
                connection = mapper.GetInputConnection(0, 0) if mapper else None
                if connection and connection.GetProducer().IsA("vtkCutter"):
                    self.section_props.add(prop)
            return result

        viewer.addMesh = tracked_add_mesh
        viewer.addLogicalVolume = tracked_add_logical_volume

    def actor_key(self, actor):
        return self.actor_keys.get(actor, ())

    def apply(self):
        for actor in self.viewer.actors:
            if self.actor_key(actor) in self.hidden:
                actor.SetVisibility(False)
        for key in self.hidden:
            for prop in self.placement_props.get(key, ()):
                prop.SetVisibility(False)
        if not self.sections_visible:
            for prop in self.section_props:
                prop.SetVisibility(False)

    def clear_scene(self):
        self.placement_props.clear()
        self.actor_keys.clear()
        self.pending_paths.clear()
        self.section_props.clear()

    def toggle_sections(self):
        self.sections_visible = not self.sections_visible
        for key, props in self.placement_props.items():
            for prop in props:
                if prop in self.section_props:
                    prop.SetVisibility(self.sections_visible and key not in self.hidden)
        print(f"Cross-section highlights {'enabled' if self.sections_visible else 'disabled'}")

    def restore(self, key):
        for actor in self.viewer.actors:
            if self.actor_key(actor) == key:
                actor.SetVisibility(True)
        for prop in self.placement_props.get(key, ()):
            prop.SetVisibility(self.sections_visible or prop not in self.section_props)

    def pick_at(self, x, y):
        import vtk

        picker = vtk.vtkPropPicker()
        picker.PickFromListOn()
        for actor in self.viewer.actors:
            if actor.GetVisibility():
                picker.AddPickList(actor)
        picker.Pick(x, y, 0, self.viewer.ren)
        return picker.GetActor()

    def hide_at(self, x, y):
        actor = self.pick_at(x, y)
        if actor is None:
            print("No volume under the pointer.")
            return False
        key = self.actor_key(actor)
        self.hidden.add(key)
        self.history.append(key)
        self.apply()
        print(f"Hidden: {key if key else 'world boundary'}")
        return True

    def hide_key(self, key):
        if key not in self.hidden:
            self.hidden.add(key)
            self.history.append(key)
        self.apply()

    def show_key(self, key):
        if key in self.hidden:
            self.hidden.discard(key)
            if key in self.history:
                self.history.remove(key)
            self.restore(key)

    def undo(self):
        if not self.history:
            print("No hidden volumes to restore.")
            return False
        key = self.history.pop()
        self.hidden.remove(key)
        self.restore(key)
        print(f"Restored: {key if key else 'world boundary'}")
        return True

    def show_all(self):
        if not self.hidden:
            return False
        for key in self.hidden:
            self.restore(key)
        self.hidden.clear()
        self.history.clear()
        print("Restored all hidden volumes.")
        return True


class VolumeNameDisplay:
    """Identify a picked placement on a right-click, retaining right-drag zoom."""

    def __init__(self, viewer, visibility, world):
        import vtk

        self.viewer = viewer
        self.visibility = visibility
        self.world = world
        self.press_position = None
        self.dragged = False
        self.label = vtk.vtkTextActor()
        self.label.SetPosition(10, 35)
        self.label.GetTextProperty().SetFontSize(18)
        self.label.GetTextProperty().SetColor(0, 0, 0)
        self.label.PickableOff()
        viewer.ren.AddViewProp(self.label)

        style = viewer.iren.GetInteractorStyle()
        style.AddObserver("RightButtonPressEvent", self.on_press)
        style.AddObserver("RightButtonReleaseEvent", self.on_release)
        viewer.iren.AddObserver("MouseMoveEvent", self.on_move, 1.0)

    def on_press(self, style, event):
        self.press_position = self.viewer.iren.GetEventPosition()
        self.dragged = False
        style.OnRightButtonDown()

    def on_move(self, interactor, event):
        if self.press_position is not None:
            x, y = interactor.GetEventPosition()
            px, py = self.press_position
            if (x - px) ** 2 + (y - py) ** 2 > 9:
                self.dragged = True

    def on_release(self, style, event):
        style.OnRightButtonUp()
        self.on_move(self.viewer.iren, event)
        if self.press_position is not None and not self.dragged:
            actor = self.visibility.pick_at(*self.viewer.iren.GetEventPosition())
            text = ""
            if actor is not None:
                name = getattr(actor, "name", None)
                if name is None and self.world.type == "logical":
                    text = f"Logical volume: {self.world.name} (world)"
                elif name is not None and name.endswith("_actor"):
                    placement = self.world.registry.physicalVolumeDict.get(name[:-6])
                    if placement is not None:
                        text = f"Logical volume: {placement.logicalVolume.name} | Placement: {placement.name}"
            self.label.SetInput(text)
            self.viewer.renWin.Render()
        self.press_position = None

    def set_world(self, world):
        self.world = world
        self.label.SetInput("")
        self.viewer.ren.AddViewProp(self.label)


def clear_viewer_geometry(viewer):
    """Clear cached meshes as well as actors before rebuilding a changed scene."""
    viewer.ren.RemoveAllViewProps()
    for name in ("localmeshes", "localmeshesOverlap", "filters", "filtersOverlap",
                 "physicalMapperMap", "physicalMapperMapOverlap",
                 "physicalActorMap", "physicalActorMapOverlap"):
        getattr(viewer, name).clear()
    for name in ("actors", "actorsOverlap", "mappers", "mappersOverlap",
                 "xcutters", "ycutters", "zcutters"):
        getattr(viewer, name).clear()


def apply_world_colour(viewer, world):
    """Apply logical-volume color to the separately drawn world boundary."""
    options = getattr(world, "visOptions", None)
    if world.type == "logical" and options is not None:
        viewer.actors[0].GetProperty().SetColor(*options.getColour())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="View geometry files with pyg4ometry VtkViewer (GDML, STL, STEP, FLUKA)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    parser.add_argument("geometry_file", help="Geometry file to visualize (.gdml, .stl, .step, .stp, .inp)")
    parser.add_argument("--list-volumes", action="store_true", 
                        help="List all logical volumes and their materials")
    parser.add_argument("--list-materials", action="store_true",
                        help="List all available materials")
    parser.add_argument("--change-material", nargs=2, metavar=("VOLUME", "MATERIAL"),
                        action="append", help="Change material of a volume (GDML only, can be used multiple times)")
    parser.add_argument("--save", metavar="FILE", help="Save modified geometry to new GDML file")
    parser.add_argument("--flat", action="store_true",
                        help="Use flat tessellated solid for STEP files (instead of hierarchy)")
    parser.add_argument("--parent-window", type=int, metavar="XID",
                        help="Embed the viewer in an existing X11 window (used by the editor GUI)")
    parser.add_argument("--embed-size", metavar="WxH", default="1024x768",
                        help="Initial size when embedded (default: 1024x768)")
    parser.add_argument("--watch", action="store_true",
                        help="Watch file for changes and auto-reload (GDML only)")
    
    args = parser.parse_args()
    geometry_file = args.geometry_file
    
    if not os.path.exists(geometry_file):
        print(f"Error: File not found: {geometry_file}")
        sys.exit(1)

    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        print("Error: No X display is available for the interactive VTK viewer.")
        print("Run this command from a graphical desktop session, or connect with X11 forwarding enabled (for example, ssh -X).")
        sys.exit(1)
    
    # Import VTK and pyg4ometry AFTER clearing sys.modules
    import vtk
    import pyg4ometry
    
    # Load geometry (auto-detects format)
    try:
        reg, world_lv, file_format = load_geometry(geometry_file, use_flat=args.flat)
        print(f"✓ Loaded {file_format.upper()} geometry successfully")
    except Exception as e:
        print(f"Error loading geometry: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    
    # Handle listing operations
    if args.list_volumes:
        list_volumes(reg)
    
    if args.list_materials:
        list_materials(reg)
    
    # Handle material changes (GDML only)
    if args.change_material:
        if file_format != 'gdml':
            print(f"Warning: Material changes only supported for GDML files, not {file_format.upper()}")
        else:
            print("\nApplying material changes:")
            for volume_name, material_name in args.change_material:
                change_material(reg, volume_name, material_name)
    
    # Save modified geometry if requested (GDML only)
    if args.save:
        if file_format != 'gdml':
            print(f"Warning: Saving only supported for GDML files, not {file_format.upper()}")
        else:
            print(f"\nSaving modified geometry to: {args.save}")
            writer = pyg4ometry.gdml.Writer()
            writer.addDetector(reg)
            writer.write(args.save)
            print(f"✓ Saved to {args.save}")
    
    # Create VtkViewer and add geometry
    viewer = pyg4ometry.visualisation.VtkViewer()
    visibility = PlacementVisibility(viewer)
    viewer.addLogicalVolume(world_lv)
    apply_world_colour(viewer, world_lv)
    volume_name_display = VolumeNameDisplay(viewer, visibility, world_lv)

    controls_text = vtk.vtkTextActor()
    controls_text.SetInput("H: hide under pointer   U: undo   V: show all   C: clipping   X: sections")
    controls_text.SetPosition(10, 10)
    controls_text.GetTextProperty().SetFontSize(15)
    controls_text.GetTextProperty().SetColor(0, 0, 0)
    viewer.ren.AddViewProp(controls_text)
    
    # Add clipping plane for sectioned view
    # Create a clipping plane along Z-axis
    clipPlane = vtk.vtkPlane()
    clipPlane.SetOrigin(0, 0, 0)
    clipPlane.SetNormal(0, 0, 1)  # Normal pointing in +Z direction
    
    # Track clipping state
    clipping_enabled = [True]  # Use list to allow modification in nested function
    
    # Add clipping plane to all mappers initially
    for mapper in viewer.mappers:
        mapper.AddClippingPlane(clipPlane)
    
    # Create interactive plane widget for adjusting clip plane
    planeWidget = vtk.vtkImplicitPlaneWidget()
    planeWidget.SetInteractor(viewer.iren)
    planeWidget.SetPlaceFactor(1.25)
    planeWidget.PlaceWidget(viewer.ren.ComputeVisiblePropBounds())
    planeWidget.SetOrigin(clipPlane.GetOrigin())
    planeWidget.SetNormal(clipPlane.GetNormal())
    planeWidget.DrawPlaneOff()  # Don't draw the plane surface, just the outline
    planeWidget.OutlineTranslationOff()
    planeWidget.ScaleEnabledOff()
    
    # Callback to update clipping plane when widget is moved
    def updateClipPlane(obj, event):
        obj.GetPlane(clipPlane)
        viewer.renWin.Render()
    
    planeWidget.AddObserver("InteractionEvent", updateClipPlane)
    planeWidget.On()
    
    # Add keyboard callbacks for clipping and placement visibility.
    def keyPressCallback(obj, event):
        key = obj.GetKeySym().lower()
        if key == 'h':
            if visibility.hide_at(*obj.GetEventPosition()):
                viewer.renWin.Render()
        elif key == 'u':
            if visibility.undo():
                viewer.renWin.Render()
        elif key == 'v':
            if visibility.show_all():
                viewer.renWin.Render()
        elif key == 'x':
            visibility.toggle_sections()
            viewer.renWin.Render()
        elif key == 'c':
            clipping_enabled[0] = not clipping_enabled[0]
            if clipping_enabled[0]:
                # Enable clipping
                for mapper in viewer.mappers:
                    mapper.AddClippingPlane(clipPlane)
                planeWidget.On()
                print("Clipping enabled")
            else:
                # Disable clipping
                for mapper in viewer.mappers:
                    mapper.RemoveAllClippingPlanes()
                planeWidget.Off()
                print("Clipping disabled")
            viewer.renWin.Render()
    
    viewer.iren.AddObserver('KeyPressEvent', keyPressCallback)
    
    print("\nStarting interactive viewer...")
    print("Rotate: Left mouse | Zoom: Right mouse | Pan: Middle mouse")
    print("Hover over a volume and press 'h' to hide; 'u' restores the last, 'v' restores all")
    print("Press 'q' in window to quit")
    
    # Configure render window
    width, height = (int(value) for value in args.embed_size.lower().split("x"))
    if args.parent_window:
        viewer.renWin.SetParentId("_%016x_p_void" % args.parent_window)
        viewer.renWin.SetSize(width, height)
    else:
        viewer.renWin.SetSize(1024, 768)
    viewer.renWin.SetWindowName(f"pyg4ometry Viewer - {os.path.basename(geometry_file)} [{file_format.upper()}]")
    viewer.ren.ResetCamera()
    
    # Force initial render before starting interactor
    viewer.renWin.Render()
    
    print(f"\n{'='*60}")
    print(f"Geometry Type: {file_format.upper()}")
    print(f"Window created. If you don't see it, check your X server.")
    print("Controls:")
    print("  Rotate: Left mouse button")
    print("  Zoom:   Right mouse button or scroll wheel")
    print("  Identify volume: Right-click without dragging")
    print("  Pan:    Middle mouse button")
    print("  Clipping: Click and drag the plane widget")
    print("  Toggle Clipping: Press 'c' key")
    print("  Toggle origin cross-section highlights: Press 'x' key")
    print("  Hide placement: Point at it and press 'h'")
    print("  Restore: Press 'u' to undo or 'v' to show all")
    print("  Quit:   Press 'q' in the window")
    if args.watch and file_format == 'gdml':
        print("\n  AUTO-REFRESH: Enabled - watching for file changes")
    print(f"{'='*60}\n")
    
    # Apply hide/show commands sent by the editor GUI (one JSON object per line).
    command_file = geometry_file + ".viewcmd"
    command_state = {"done": 0}

    def check_commands(obj, event):
        try:
            if not os.path.exists(command_file):
                command_state["done"] = 0
                return
            import json

            with open(command_file, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
            if len(lines) <= command_state["done"]:
                return
            for line in lines[command_state["done"]:]:
                command = json.loads(line)
                action = command.get("action")
                if action != "resize":
                    print(f"Editor command: {action} {len(command.get('paths', []))} placement(s)")
                if action == "resize":
                    viewer.renWin.SetSize(int(command["width"]), int(command["height"]))
                    continue
                if action == "show_all":
                    visibility.show_all()
                    continue
                for path in command.get("paths", []):
                    key = tuple((name, index) for name, index in path)
                    if action == "hide":
                        visibility.hide_key(key)
                    elif action == "show":
                        visibility.show_key(key)
            command_state["done"] = len(lines)
            viewer.renWin.Render()
        except Exception as e:
            print(f"Warning: Could not apply editor command: {e}")

    viewer.iren.AddObserver('TimerEvent', check_commands)
    viewer.iren.CreateRepeatingTimer(150)

    # Setup file watching for auto-reload if requested
    if args.watch and file_format == 'gdml':
        import time
        
        # Store state in mutable container to allow modification in callback
        watch_state = {
            'last_mtime': os.path.getmtime(geometry_file),
            'reg': reg,
            'world_lv': world_lv
        }
        
        def check_for_updates(obj, event):
            try:
                current_mtime = os.path.getmtime(geometry_file)
                if current_mtime > watch_state['last_mtime']:
                    print(f"\n[{time.strftime('%H:%M:%S')}] File changed - reloading geometry...")
                    
                    # Reload geometry
                    reader = pyg4ometry.gdml.Reader(geometry_file)
                    watch_state['reg'] = reader.getRegistry()
                    watch_state['world_lv'] = watch_state['reg'].getWorldVolume()
                    
                    # Clear and rebuild scene
                    clear_viewer_geometry(viewer)
                    visibility.clear_scene()
                    viewer.addLogicalVolume(watch_state['world_lv'])
                    apply_world_colour(viewer, watch_state['world_lv'])
                    visibility.apply()
                    volume_name_display.set_world(watch_state['world_lv'])
                    viewer.ren.AddViewProp(controls_text)
                    
                    # Reapply clipping if enabled
                    if clipping_enabled[0]:
                        for mapper in viewer.mappers:
                            mapper.AddClippingPlane(clipPlane)
                    
                    viewer.ren.ResetCamera()
                    viewer.renWin.Render()
                    watch_state['last_mtime'] = current_mtime
                    print("✓ Geometry reloaded")
            except Exception as e:
                print(f"Warning: Could not reload geometry: {e}")
        
        # Add timer to check for file changes every 500ms
        viewer.iren.AddObserver('TimerEvent', check_for_updates)
        viewer.iren.CreateRepeatingTimer(500)
    
    # Start interactive event loop (blocks until window is closed)
    # This allows full 3D interaction with the geometry
    viewer.iren.Initialize()
    viewer.iren.Start()
    
    print("Viewer closed.")
