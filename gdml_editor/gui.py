#!/usr/bin/env python3
"""GUI application for editing GDML geometry files.

Built on the same approach as run_vtkviewer.py, this provides a graphical
interface for:
  1. Opening GDML files
  2. Displaying logical volume structure
  3. Picking volumes and viewing properties
  4. Changing materials
  5. Saving modified geometry
  6. Viewing in VTK viewer

Fixes the same sys.modules issue as run_vtkviewer.py.
"""

import sys
import os
import json
import math
import re
import struct
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
from pathlib import Path

# FIX: Clear any cached VtkViewer modules that cause the frozen runpy warning
modules_to_clear = [k for k in sys.modules.keys() if 'VtkViewer' in k]
for mod in modules_to_clear:
    del sys.modules[mod]


def _parse_compound_formula(formula):
    """Parse an element formula, including parenthesized groups."""
    if not isinstance(formula, str) or not formula.strip():
        return None

    index = 0
    length = len(formula)

    def parse_group(stop_on_close=False):
        nonlocal index
        counts = {}
        closed = False
        while index < length:
            char = formula[index]
            if char == ")" and stop_on_close:
                index += 1
                closed = True
                break
            if char == "(":
                index += 1
                nested = parse_group(stop_on_close=True)
                if nested is None or not nested:
                    return None
                multiplier_match = re.match(r"\d+", formula[index:])
                multiplier = int(multiplier_match.group()) if multiplier_match else 1
                if multiplier_match:
                    index += len(multiplier_match.group())
                for symbol, count in nested.items():
                    counts[symbol] = counts.get(symbol, 0) + count * multiplier
                continue
            if char == ")" or not char.isalpha():
                return None
            match = re.match(r"[A-Z][a-z]*", formula[index:])
            if not match:
                return None
            symbol = match.group()
            index += len(symbol)
            count_match = re.match(r"\d+", formula[index:])
            count = int(count_match.group()) if count_match else 1
            if count_match:
                index += len(count_match.group())
            counts[symbol] = counts.get(symbol, 0) + count
        if stop_on_close:
            return counts if closed else None
        return counts

    parsed = parse_group()
    if parsed is None or index != length:
        return None
    return parsed


class UserMaterialDatabase:
    """Persistent store for user-defined compound and mixture materials."""

    def __init__(self, db_file="user_materials.json"):
        self.db_file = Path.home() / ".gdml_editor" / db_file
        self.materials = {}
        self.load()

    def load(self):
        if not self.db_file.exists():
            return
        try:
            with self.db_file.open("r", encoding="utf-8") as stream:
                self.materials = json.load(stream)
        except (OSError, ValueError):
            self.materials = {}

    def save(self):
        self.db_file.parent.mkdir(parents=True, exist_ok=True)
        with self.db_file.open("w", encoding="utf-8") as stream:
            json.dump(self.materials, stream, indent=2)

    def add_material(self, name, material_data):
        self.materials[name] = material_data
        self.save()

    def remove_material(self, name):
        if name not in self.materials:
            return False
        del self.materials[name]
        self.save()
        return True

    def get_material(self, name):
        return self.materials.get(name)

    def list_materials(self):
        return sorted(self.materials)


class MaterialDefinitionDialog:
    """Create or edit a user-defined material."""

    ELEMENTS = [
        "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg",
        "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca", "Sc", "Ti", "V", "Cr",
        "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr",
        "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd",
        "In", "Sn", "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
        "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu", "Hf",
        "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg", "Tl", "Pb", "Bi", "Po",
        "At", "Rn", "Fr", "Ra", "Ac", "Th", "Pa", "U", "Np", "Pu", "Am", "Cm",
        "Bk", "Cf", "Es", "Fm", "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs",
        "Mt", "Ds", "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
    ]

    def __init__(self, parent, user_db, material_name=None):
        self.user_db = user_db
        self.material_name = material_name
        self.result = None
        self.dialog = tk.Toplevel(parent)
        self.dialog.title("Edit Material" if material_name else "Define Material")
        self.dialog.geometry("620x520")
        self.dialog.transient(parent)
        self.dialog.grab_set()
        self._build_ui()
        if material_name:
            self._load(material_name)

    def _build_ui(self):
        frame = ttk.Frame(self.dialog, padding=10)
        frame.pack(fill=tk.BOTH, expand=True)
        self.name_var = tk.StringVar(value=self.material_name or "")
        self.type_var = tk.StringVar(value="compound")
        self.density_var = tk.StringVar()
        self.unit_var = tk.StringVar(value="g/cm3")
        self.composition_var = tk.StringVar()
        self.state_var = tk.StringVar(value="solid")

        for label, variable in (("Material name:", self.name_var), ("Density:", self.density_var)):
            row = ttk.Frame(frame)
            row.pack(fill=tk.X, pady=4)
            ttk.Label(row, text=label, width=18).pack(side=tk.LEFT)
            ttk.Entry(row, textvariable=variable, state="readonly" if self.material_name and variable is self.name_var else "normal").pack(side=tk.LEFT, fill=tk.X, expand=True)
        unit_row = ttk.Frame(frame)
        unit_row.pack(fill=tk.X, pady=4)
        ttk.Label(unit_row, text="Density unit:", width=18).pack(side=tk.LEFT)
        ttk.Combobox(unit_row, textvariable=self.unit_var, values=("g/cm3", "mg/cm3", "kg/m3"), state="readonly").pack(side=tk.LEFT)

        type_row = ttk.Frame(frame)
        type_row.pack(fill=tk.X, pady=4)
        ttk.Label(type_row, text="Composition:", width=18).pack(side=tk.LEFT)
        ttk.Radiobutton(type_row, text="Compound formula", variable=self.type_var, value="compound", command=self._refresh_composition).pack(side=tk.LEFT)
        ttk.Radiobutton(type_row, text="Element mixture", variable=self.type_var, value="mixture", command=self._refresh_composition).pack(side=tk.LEFT)
        self.composition_frame = ttk.LabelFrame(frame, text="Composition", padding=8)
        self.composition_frame.pack(fill=tk.BOTH, expand=True, pady=8)
        self._refresh_composition()

        state_row = ttk.Frame(frame)
        state_row.pack(fill=tk.X, pady=4)
        ttk.Label(state_row, text="State:", width=18).pack(side=tk.LEFT)
        ttk.Combobox(state_row, textvariable=self.state_var, values=("solid", "liquid", "gas"), state="readonly").pack(side=tk.LEFT)
        buttons = ttk.Frame(frame)
        buttons.pack(fill=tk.X, pady=8)
        ttk.Button(buttons, text="Cancel", command=self.dialog.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(buttons, text="Save Material", command=self._save).pack(side=tk.RIGHT, padx=4)

    def _refresh_composition(self):
        for child in self.composition_frame.winfo_children():
            child.destroy()
        if self.type_var.get() == "compound":
            ttk.Label(self.composition_frame, text="Molecular formula (for example H2O or SiO2):").pack(anchor=tk.W)
            ttk.Entry(self.composition_frame, textvariable=self.composition_var).pack(fill=tk.X, pady=6)
            return
        ttk.Label(self.composition_frame, text="Enter element symbols and mass fractions separated by commas.").pack(anchor=tk.W)
        ttk.Label(self.composition_frame, text="Example: Fe:0.68, Cr:0.17, Ni:0.12, Mo:0.03").pack(anchor=tk.W)
        ttk.Entry(self.composition_frame, textvariable=self.composition_var).pack(fill=tk.X, pady=6)

    def _load(self, name):
        data = self.user_db.get_material(name) or {}
        self.type_var.set(data.get("type", "compound"))
        self.density_var.set(str(data.get("density", "")))
        self.unit_var.set(data.get("density_unit", "g/cm3"))
        self.state_var.set(data.get("state", "solid"))
        composition = data.get("composition", "")
        if isinstance(composition, list):
            composition = ", ".join(f"{item['element']}:{item['fraction']}" for item in composition)
        self.composition_var.set(composition)
        self._refresh_composition()

    def _save(self):
        name = self.name_var.get().strip()
        try:
            density = float(self.density_var.get())
            if not name or density <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Error", "Enter a material name and positive density.")
            return
        raw = self.composition_var.get().strip()
        if self.type_var.get() == "compound":
            parsed_formula = _parse_compound_formula(raw)
            if parsed_formula is None or any(symbol not in self.ELEMENTS for symbol in parsed_formula):
                messagebox.showerror("Error", "Enter a valid molecular formula.")
                return
            composition = raw
        else:
            composition = []
            try:
                for item in raw.split(","):
                    element, fraction = item.split(":", 1)
                    if element.strip() not in self.ELEMENTS:
                        raise ValueError
                    composition.append({"element": element.strip(), "fraction": float(fraction)})
                if not composition or abs(sum(item["fraction"] for item in composition) - 1.0) > 0.001:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Error", "Mixture fractions must use valid elements and sum to 1.0.")
                return
        self.user_db.add_material(name, {"type": self.type_var.get(), "density": density, "density_unit": self.unit_var.get(), "composition": composition, "state": self.state_var.get()})
        self.result = name
        self.dialog.destroy()


class MaterialManagementDialog:
    """List and remove persisted user-defined materials."""

    def __init__(self, parent, user_db, app):
        self.user_db = user_db
        self.app = app
        self.dialog = tk.Toplevel(parent)
        self.dialog.title("Manage User Materials")
        self.dialog.geometry("520x360")
        self.dialog.transient(parent)
        self.dialog.grab_set()
        self.listbox = tk.Listbox(self.dialog)
        self.listbox.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        buttons = ttk.Frame(self.dialog)
        buttons.pack(fill=tk.X, padx=10, pady=(0, 10))
        ttk.Button(buttons, text="New Material", command=self.new_material).pack(side=tk.LEFT)
        ttk.Button(buttons, text="Edit Selected", command=self.edit_material).pack(side=tk.LEFT, padx=4)
        ttk.Button(buttons, text="Delete Selected", command=self.delete_material).pack(side=tk.LEFT)
        ttk.Button(buttons, text="Close", command=self.dialog.destroy).pack(side=tk.RIGHT)
        self.refresh()

    def refresh(self):
        self.listbox.delete(0, tk.END)
        for name in self.user_db.list_materials():
            self.listbox.insert(tk.END, name)

    def _selected(self):
        selected = self.listbox.curselection()
        return self.listbox.get(selected[0]) if selected else None

    def new_material(self):
        dialog = MaterialDefinitionDialog(self.dialog, self.user_db)
        self.dialog.wait_window(dialog.dialog)
        self.refresh()
        self.app.update_user_material_list()

    def edit_material(self):
        name = self._selected()
        if name:
            dialog = MaterialDefinitionDialog(self.dialog, self.user_db, name)
            self.dialog.wait_window(dialog.dialog)
            self.refresh()
            self.app.update_user_material_list()

    def delete_material(self):
        name = self._selected()
        if name and messagebox.askyesno("Delete Material", f"Delete '{name}'?"):
            self.user_db.remove_material(name)
            self.refresh()
            self.app.update_user_material_list()


SOLID_PARAMETERS = {
    "Box": (("pX", "X (full length)"), ("pY", "Y (full length)"), ("pZ", "Z (full length)")),
    "Tubs": (("pRMin", "Inner radius"), ("pRMax", "Outer radius"), ("pDz", "Z (full length)"),
             ("pSPhi", "Start phi"), ("pDPhi", "Delta phi")),
    "Cons": (("pRmin1", "Inner radius at -Z"), ("pRmax1", "Outer radius at -Z"),
             ("pRmin2", "Inner radius at +Z"), ("pRmax2", "Outer radius at +Z"),
             ("pDz", "Z (full length)"), ("pSPhi", "Start phi"), ("pDPhi", "Delta phi")),
    "Sphere": (("pRmin", "Inner radius"), ("pRmax", "Outer radius"),
               ("pSPhi", "Start phi"), ("pDPhi", "Delta phi"),
               ("pSTheta", "Start theta"), ("pDTheta", "Delta theta")),
    "Torus": (("pRmin", "Inner radius"), ("pRmax", "Outer radius"),
              ("pRtor", "Swept radius"), ("pSPhi", "Start phi"), ("pDPhi", "Delta phi")),
}


def solid_parameter_text(value, registry):
    """Use the same representation as the GDML writer for defines and expressions."""
    from pyg4ometry.gdml import Writer
    writer = Writer()
    writer.registry = registry
    return writer.getValueOrExpr(value)


def edit_solid_parameters(registry, volume, parameters):
    """Replace a volume's primitive solid without changing other solid references."""
    from pyg4ometry import geant4 as g4
    from pyg4ometry.gdml import Units
    from pyg4ometry.visualisation import Mesh

    solid = volume.solid
    shape = type(solid).__name__
    fields = SOLID_PARAMETERS[shape]
    values = {}
    evaluated = {}
    for name, _ in fields:
        text = parameters[name].strip()
        if not text:
            raise ValueError(f"{name} cannot be empty")
        original = getattr(solid, name)
        values[name] = original if text == solid_parameter_text(original, registry) else text
        try:
            evaluated[name] = float(solid.evaluateParameter(values[name]))
        except Exception as exc:
            raise ValueError(f"Invalid expression for {name}: {text}") from exc
        if not math.isfinite(evaluated[name]):
            raise ValueError(f"{name} must be finite")

    if shape == "Box":
        if any(evaluated[k] <= 0 for k in ("pX", "pY", "pZ")):
            raise ValueError("Box lengths must be positive")
    else:
        if "pDz" in evaluated and evaluated["pDz"] <= 0:
            raise ValueError("Z length must be positive")
        pairs = (("pRMin", "pRMax"),) if shape == "Tubs" else (
            (("pRmin1", "pRmax1"), ("pRmin2", "pRmax2")) if shape == "Cons"
            else (("pRmin", "pRmax"),)
        )
        for inner, outer in pairs:
            if evaluated[inner] < 0 or evaluated[outer] < 0 or evaluated[inner] > evaluated[outer]:
                raise ValueError("Radii must be non-negative and inner radii cannot exceed outer radii")
            if shape != "Cons" and evaluated[inner] == evaluated[outer]:
                raise ValueError("Outer radius must exceed inner radius")
        if shape == "Cons" and all(evaluated[inner] == evaluated[outer] for inner, outer in pairs):
            raise ValueError("The cone must have nonzero thickness")
        if shape == "Torus" and evaluated["pRtor"] <= evaluated["pRmax"]:
            raise ValueError("Swept radius must exceed outer radius")
        angle_unit = Units.unit(solid.aunit)
        if not angle_unit:
            raise ValueError(f"Unsupported angle unit: {solid.aunit}")
        if not 0 < evaluated["pDPhi"] * angle_unit <= 2 * math.pi + 1e-12:
            raise ValueError("Delta phi must be greater than zero and at most 360 degrees")
        if shape == "Sphere":
            start = evaluated["pSTheta"] * angle_unit
            delta = evaluated["pDTheta"] * angle_unit
            if start < 0 or delta <= 0 or start + delta > math.pi + 1e-12:
                raise ValueError("Theta must lie between 0 and 180 degrees")

    if all(values[name] is getattr(solid, name) for name, _ in fields):
        return False

    name = f"{solid.name}_edited"
    suffix = 2
    while name in registry.solidDict:
        name = f"{solid.name}_edited_{suffix}"
        suffix += 1
    kwargs = {"lunit": solid.lunit, "addRegistry": False}
    for attr in ("aunit", "nslice", "nstack"):
        if hasattr(solid, attr):
            kwargs[attr] = getattr(solid, attr)
    new_solid = getattr(g4.solid, shape)(
        name, *(values[key] for key, _ in fields), registry, **kwargs
    )
    new_mesh = Mesh(new_solid)
    registry.addSolid(new_solid)
    volume.solid = new_solid
    volume.mesh = new_mesh
    for lv in registry.logicalVolumeDict.values():
        if hasattr(lv, "overlapChecked"):
            lv.overlapChecked = False
        mesh = getattr(lv, "mesh", None)
        if mesh is not None:
            mesh.overlapmeshes.clear()
    return True


def _invalidate_overlaps(registry):
    for volume in registry.logicalVolumeDict.values():
        if hasattr(volume, "overlapChecked"):
            volume.overlapChecked = False
        mesh = getattr(volume, "mesh", None)
        if mesh is not None:
            mesh.overlapmeshes.clear()


def _placement_vectors(registry, name, values, units):
    from pyg4ometry import gdml

    vectors = []
    used_names = set(registry.defineDict)
    for pv in registry.physicalVolumeDict.values():
        for kind in ("position", "rotation", "scale"):
            vector = getattr(pv, kind, None)
            if vector is not None:
                used_names.add(vector.name)
    for kind, cls in (("position", gdml.Position), ("rotation", gdml.Rotation)):
        text = [value.strip() for value in values[kind]]
        if any(not value for value in text):
            raise ValueError(f"{kind.capitalize()} components cannot be empty")
        vector_name = f"{name}_{kind}_edited"
        while vector_name in used_names:
            vector_name += "_"
        used_names.add(vector_name)
        try:
            vector = cls(vector_name, *text, units[kind], registry, False)
            evaluated = vector.eval()
        except Exception as exc:
            raise ValueError(f"Invalid {kind} expression: {exc}") from exc
        if not all(math.isfinite(value) for value in evaluated):
            raise ValueError(f"{kind.capitalize()} components must be finite")
        vectors.append(vector)
    return vectors


def _check_placement_cycle(mother, child):
    pending = [child]
    visited = set()
    while pending:
        volume = pending.pop()
        if volume is mother:
            raise ValueError("A placement cannot create a recursive volume hierarchy")
        if id(volume) in visited:
            continue
        visited.add(id(volume))
        pending.extend(pv.logicalVolume for pv in volume.daughterVolumes
                       if getattr(pv, "logicalVolume", None) is not None)


def insert_physical_volume(registry, name, mother, child, values, units, copy_number):
    from pyg4ometry import geant4 as g4

    if not name or name in registry.physicalVolumeDict:
        raise ValueError("Physical volume name must be nonempty and unique")
    _check_placement_cycle(mother, child)
    position, rotation = _placement_vectors(registry, name, values, units)
    pv = g4.PhysicalVolume(rotation, position, child, name, mother, registry,
                           copyNumber=copy_number)
    _invalidate_overlaps(registry)
    return pv


def edit_physical_volume(registry, pv, name, values, copy_number):
    if not name or (name != pv.name and name in registry.physicalVolumeDict):
        raise ValueError("Physical volume name must be nonempty and unique")
    old_values = {
        kind: [solid_parameter_text(getattr(getattr(pv, kind), axis), registry)
               for axis in "xyz"]
        for kind in ("position", "rotation")
    }
    units = {kind: getattr(pv, kind).unit for kind in old_values}
    position, rotation = _placement_vectors(registry, name, values, units)
    changed = name != pv.name or copy_number != pv.copyNumber
    for kind, vector in (("position", position), ("rotation", rotation)):
        if [v.strip() for v in values[kind]] != old_values[kind]:
            setattr(pv, kind, vector)
            changed = True
    if name != pv.name:
        old_name = pv.name
        del registry.physicalVolumeDict[old_name]
        pv.name = name
        registry.physicalVolumeDict[name] = pv
        daughters = pv.motherVolume._daughterVolumesDict
        if daughters.get(old_name) is pv:
            del daughters[old_name]
        daughters[name] = pv
    pv.copyNumber = copy_number
    if changed:
        _invalidate_overlaps(registry)
    return changed


def plan_physical_volume_removal(registry, pv):
    """Find the placements and unreferenced logical volumes removed together."""
    from collections import Counter

    def reachable(skip=None):
        found = set()
        logical = set()
        volumes = [registry.getWorldVolume()]
        visited = set()
        while volumes:
            volume = volumes.pop()
            if id(volume) in visited:
                continue
            visited.add(id(volume))
            logical.add(id(volume))
            for daughter in volume.daughterVolumes:
                if daughter is skip:
                    continue
                found.add(id(daughter))
                child = getattr(daughter, "logicalVolume", None)
                if child is not None:
                    volumes.append(child)
        return found, logical

    counts = Counter(id(item.logicalVolume) for item in registry.physicalVolumeDict.values())
    placements = []
    logical_volumes = []
    pending = [pv]
    seen = set()
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        if registry.physicalVolumeDict.get(item.name) is not item or item not in item.motherVolume.daughterVolumes:
            raise ValueError(f"Placement '{item.name}' is not consistently registered")
        seen.add(id(item))
        placements.append(item)
        volume = item.logicalVolume
        counts[id(volume)] -= 1
        if counts[id(volume)] == 0 and volume is not registry.getWorldVolume():
            if registry.logicalVolumeDict.get(volume.name) is not volume:
                raise ValueError(f"Logical volume '{volume.name}' is not consistently registered")
            logical_volumes.append(volume)
            pending.extend(volume.daughterVolumes)

    before_pv, before_lv = reachable()
    after_pv, after_lv = reachable(pv)
    lost_pv = before_pv - after_pv
    lost_lv = before_lv - after_lv
    removed_pv = {id(item) for item in placements}
    removed_lv = {id(volume) for volume in logical_volumes}
    for surface in registry.surfaceDict.values():
        if getattr(surface, "type", None) == "bordersurface" and any(
            id(ref) in lost_pv or id(ref) in removed_pv for ref in (surface.physref1, surface.physref2)
        ):
            raise ValueError(f"Cannot remove placement: border surface '{surface.name}' references it or an unreachable descendant")
        if getattr(surface, "type", None) == "skinsurface" and id(surface.volumeref) in (lost_lv | removed_lv):
            raise ValueError(f"Cannot remove placement: skin surface '{surface.name}' references a removed or unreachable logical volume")
    return placements, logical_volumes


def remove_physical_volume(registry, pv):
    placements, logical_volumes = plan_physical_volume_removal(registry, pv)
    for item in placements:
        item.motherVolume.daughterVolumes.remove(item)
        daughters = item.motherVolume._daughterVolumesDict
        if daughters.get(item.name) is item:
            del daughters[item.name]
        del registry.physicalVolumeDict[item.name]
    for volume in logical_volumes:
        del registry.logicalVolumeDict[volume.name]
        registry.assemblyVolumeDict.pop(volume.name, None)
    removed_names = {volume.name for volume in logical_volumes}
    registry.logicalVolumeList[:] = [name for name in registry.logicalVolumeList if name not in removed_names]
    registry.logicalVolumeUsageCountDict.clear()
    for item in registry.physicalVolumeDict.values():
        registry.logicalVolumeUsageCountDict[item.logicalVolume.name] += 1
    registry.materialUsageCount.clear()
    for volume in registry.logicalVolumeDict.values():
        if volume.type == "logical":
            registry.materialUsageCount[volume.material.name] += 1
    registry.volumeTypeCountDict["physicalVolume"] = len(registry.physicalVolumeDict)
    registry.volumeTypeCountDict["logicalVolume"] = len(registry.logicalVolumeDict)
    _invalidate_overlaps(registry)
    return logical_volumes


class EditSolidDialog:
    def __init__(self, parent, registry, volume):
        self.registry = registry
        self.volume = volume
        self.result = False
        solid = volume.solid
        self.dialog = tk.Toplevel(parent)
        self.dialog.title(f"Edit Solid - {volume.name}")
        self.dialog.transient(parent)
        self.dialog.grab_set()

        frame = ttk.Frame(self.dialog, padding=10)
        frame.pack(fill=tk.BOTH, expand=True)
        units = f"Length: {solid.lunit}"
        if hasattr(solid, "aunit"):
            units += f"    Angle: {solid.aunit}"
        ttk.Label(frame, text=f"{type(solid).__name__}    {units}").pack(anchor=tk.W, pady=5)
        ttk.Label(frame, text="Values may be numbers or GDML expressions.").pack(anchor=tk.W)
        self.variables = {}
        for name, label in SOLID_PARAMETERS[type(solid).__name__]:
            row = ttk.Frame(frame)
            row.pack(fill=tk.X, pady=3)
            ttk.Label(row, text=f"{label} ({name}):", width=28).pack(side=tk.LEFT)
            variable = tk.StringVar(value=solid_parameter_text(getattr(solid, name), registry))
            self.variables[name] = variable
            ttk.Entry(row, textvariable=variable).pack(side=tk.LEFT, fill=tk.X, expand=True)
        buttons = ttk.Frame(frame)
        buttons.pack(fill=tk.X, pady=10)
        ttk.Button(buttons, text="Cancel", command=self.dialog.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(buttons, text="Apply", command=self.apply).pack(side=tk.RIGHT, padx=4)

    def apply(self):
        try:
            self.result = edit_solid_parameters(
                self.registry, self.volume, {name: var.get() for name, var in self.variables.items()}
            )
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to edit solid:\n{exc}", parent=self.dialog)
            return
        self.dialog.destroy()


class InsertVolumeDialog:
    def __init__(self, parent, registry, world_lv):
        self.registry = registry
        self.world_lv = world_lv
        self.result = None

        self.dialog = tk.Toplevel(parent)
        self.dialog.title("Insert New Volume")
        self.dialog.geometry("700x850")
        self.dialog.transient(parent)
        self.dialog.grab_set()

        self.setup_ui()

    def setup_ui(self):
        """Create the UI for volume insertion."""
        # Main frame with simple scrolling
        main_frame = ttk.Frame(self.dialog, padding=10)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Volume Name
        name_frame = ttk.Frame(main_frame)
        name_frame.pack(fill=tk.X, pady=5)
        ttk.Label(name_frame, text="Volume Name:", width=20).pack(side=tk.LEFT)
        self.name_var = tk.StringVar(value="new_volume")
        ttk.Entry(name_frame, textvariable=self.name_var, width=30).pack(side=tk.LEFT, padx=5)

        # Shape Type
        shape_frame = ttk.Frame(main_frame)
        shape_frame.pack(fill=tk.X, pady=5)
        ttk.Label(shape_frame, text="Shape Type:", width=20).pack(side=tk.LEFT)
        self.shape_type = tk.StringVar(value="Box")
        shape_combo = ttk.Combobox(
            shape_frame,
            textvariable=self.shape_type,
            state='readonly',
            values=["Box", "Sphere", "Cylinder", "Cone", "Torus", "Tube", "STEP File", "STL File"],
            width=28,
        )
        shape_combo.pack(side=tk.LEFT, padx=5)
        shape_combo.bind('<<ComboboxSelected>>', lambda e: self.update_parameters_ui())

        # Length Unit Selection
        unit_frame = ttk.Frame(main_frame)
        unit_frame.pack(fill=tk.X, pady=5)
        ttk.Label(unit_frame, text="Length Unit:", width=20).pack(side=tk.LEFT)
        self.length_unit_var = tk.StringVar(value="mm")
        unit_combo = ttk.Combobox(
            unit_frame,
            textvariable=self.length_unit_var,
            state='readonly',
            values=["mm", "cm", "m"],
            width=10,
        )
        unit_combo.pack(side=tk.LEFT, padx=5)
        ttk.Label(unit_frame, text="(shape and position; STEP uses file units)", font=('TkDefaultFont', 8, 'italic')).pack(side=tk.LEFT)

        # Material Selection - Existing registry + NIST/G4 materials
        mat_frame = ttk.Frame(main_frame)
        mat_frame.pack(fill=tk.X, pady=5)
        ttk.Label(mat_frame, text="Material:", width=20).pack(side=tk.LEFT)
        self.material_var = tk.StringVar()

        # Get all available materials: existing + NIST/G4
        materials = self._get_all_available_materials()

        self.material_combo = ttk.Combobox(
            mat_frame,
            textvariable=self.material_var,
            values=materials,
            state='readonly',
            width=28,
        )
        self.material_combo.pack(side=tk.LEFT, padx=5)
        if materials:
            self.material_var.set(materials[0])

        # Parent Volume
        parent_frame = ttk.Frame(main_frame)
        parent_frame.pack(fill=tk.X, pady=5)
        ttk.Label(parent_frame, text="Parent Volume:", width=20).pack(side=tk.LEFT)
        self.parent_var = tk.StringVar(value=self.world_lv.name)

        # Get available logical volumes
        volumes = list(self.registry.logicalVolumeDict.keys())
        volumes.sort()

        ttk.Combobox(
            parent_frame,
            textvariable=self.parent_var,
            values=volumes,
            state='readonly',
            width=28,
        ).pack(side=tk.LEFT, padx=5)

        # Separator
        ttk.Separator(main_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)

        # Parameters Frame (dynamic based on shape)
        self.params_container = ttk.LabelFrame(main_frame, text="Shape Parameters", padding=10)
        self.params_container.pack(fill=tk.X, pady=5)

        self.update_parameters_ui()

        # Separator
        ttk.Separator(main_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)

        # Position Frame
        pos_frame = ttk.LabelFrame(main_frame, text="Position (X, Y, Z) - units in mm/cm/m", padding=10)
        pos_frame.pack(fill=tk.X, pady=5)

        pos_grid = ttk.Frame(pos_frame)
        pos_grid.pack()

        ttk.Label(pos_grid, text="X:").grid(row=0, column=0, padx=5)
        self.pos_x = tk.StringVar(value="0")
        ttk.Entry(pos_grid, textvariable=self.pos_x, width=15).grid(row=0, column=1, padx=5)

        ttk.Label(pos_grid, text="Y:").grid(row=0, column=2, padx=5)
        self.pos_y = tk.StringVar(value="0")
        ttk.Entry(pos_grid, textvariable=self.pos_y, width=15).grid(row=0, column=3, padx=5)

        ttk.Label(pos_grid, text="Z:").grid(row=0, column=4, padx=5)
        self.pos_z = tk.StringVar(value="0")
        ttk.Entry(pos_grid, textvariable=self.pos_z, width=15).grid(row=0, column=5, padx=5)

        # Rotation Frame
        rot_frame = ttk.LabelFrame(main_frame, text="Rotation (degrees)", padding=10)
        rot_frame.pack(fill=tk.X, pady=5)

        rot_grid = ttk.Frame(rot_frame)
        rot_grid.pack()

        ttk.Label(rot_grid, text="X:").grid(row=0, column=0, padx=5)
        self.rot_x = tk.StringVar(value="0")
        ttk.Entry(rot_grid, textvariable=self.rot_x, width=15).grid(row=0, column=1, padx=5)

        ttk.Label(rot_grid, text="Y:").grid(row=0, column=2, padx=5)
        self.rot_y = tk.StringVar(value="0")
        ttk.Entry(rot_grid, textvariable=self.rot_y, width=15).grid(row=0, column=3, padx=5)

        ttk.Label(rot_grid, text="Z:").grid(row=0, column=4, padx=5)
        self.rot_z = tk.StringVar(value="0")
        ttk.Entry(rot_grid, textvariable=self.rot_z, width=15).grid(row=0, column=5, padx=5)

        # Buttons at bottom
        ttk.Separator(main_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)

        button_frame = ttk.Frame(main_frame)
        button_frame.pack(fill=tk.X, pady=10)
        ttk.Button(button_frame, text="Cancel", command=self.dialog.destroy).pack(side=tk.RIGHT, padx=5)
        ttk.Button(button_frame, text="Insert Volume", command=self.insert_volume).pack(side=tk.RIGHT, padx=5)

        # Force update
        self.dialog.update_idletasks()
    
    def update_parameters_ui(self):
        """Update parameter inputs based on selected shape."""
        # Clear existing widgets
        for widget in self.params_container.winfo_children():
            widget.destroy()
        
        shape = self.shape_type.get()
        self.param_vars = {}
        
        if shape == "Box":
            self.add_param_field("pX (half-width)", "pX", "10")
            self.add_param_field("pY (half-height)", "pY", "10")
            self.add_param_field("pZ (half-depth)", "pZ", "10")
            
        elif shape == "Sphere":
            self.add_param_field("pRMax (outer radius)", "pRMax", "10")
            self.add_param_field("pRMin (inner radius, optional)", "pRMin", "0")
            self.add_param_field("pSPhi (start phi, deg)", "pSPhi", "0")
            self.add_param_field("pDPhi (delta phi, deg)", "pDPhi", "360")
            self.add_param_field("pSTheta (start theta, deg)", "pSTheta", "0")
            self.add_param_field("pDTheta (delta theta, deg)", "pDTheta", "180")
            
        elif shape == "Cylinder":
            self.add_param_field("pRMax (outer radius)", "pRMax", "10")
            self.add_param_field("pRMin (inner radius)", "pRMin", "0")
            self.add_param_field("pDz (half-length)", "pDz", "20")
            self.add_param_field("pSPhi (start phi, deg)", "pSPhi", "0")
            self.add_param_field("pDPhi (delta phi, deg)", "pDPhi", "360")
            
        elif shape == "Cone":
            self.add_param_field("pRMin1 (inner radius at -pDz)", "pRMin1", "0")
            self.add_param_field("pRMax1 (outer radius at -pDz)", "pRMax1", "5")
            self.add_param_field("pRMin2 (inner radius at +pDz)", "pRMin2", "0")
            self.add_param_field("pRMax2 (outer radius at +pDz)", "pRMax2", "10")
            self.add_param_field("pDz (half-length)", "pDz", "20")
            self.add_param_field("pSPhi (start phi, deg)", "pSPhi", "0")
            self.add_param_field("pDPhi (delta phi, deg)", "pDPhi", "360")
            
        elif shape == "Torus":
            self.add_param_field("pRMin (inner radius)", "pRMin", "5")
            self.add_param_field("pRMax (outer radius)", "pRMax", "10")
            self.add_param_field("pRTor (swept radius)", "pRTor", "20")
            self.add_param_field("pSPhi (start phi, deg)", "pSPhi", "0")
            self.add_param_field("pDPhi (delta phi, deg)", "pDPhi", "360")
            
        elif shape == "Tube":
            self.add_param_field("pRMin (inner radius)", "pRMin", "5")
            self.add_param_field("pRMax (outer radius)", "pRMax", "10")
            self.add_param_field("pDz (half-length)", "pDz", "20")
            self.add_param_field("pSPhi (start phi, deg)", "pSPhi", "0")
            self.add_param_field("pDPhi (delta phi, deg)", "pDPhi", "360")
        
        elif shape == "STEP File":
            self.add_file_selector("STEP File (.step, .stp)", "step_file")
            self.add_option_checkbox("Use flat tessellation (single solid)", "use_flat")
            ttk.Label(self.params_container, text="STEP solids are tessellated; hierarchy is preserved unless flattened.",
                     font=('TkDefaultFont', 8, 'italic'), foreground='gray').pack(pady=5)
        
        elif shape == "STL File":
            self.add_file_selector("STL File (.stl)", "stl_file")
            self.add_option_checkbox("Center bounding box at local origin", "center_stl", default=True)
            ttk.Label(self.params_container, text="STL coordinates use the selected length unit.",
                     font=('TkDefaultFont', 8, 'italic'), foreground='gray').pack(pady=5)
    
    def _get_all_available_materials(self):
        """Get combined list of existing and NIST/G4 materials."""
        materials = []
        
        # Existing materials in registry
        materials.extend(list(self.registry.materialDict.keys()))
        
        # ALL NIST/G4 materials using pyg4ometry's built-in list
        import pyg4ometry.geant4 as g4
        try:
            nist_list = g4.getNistMaterialList()
            for mat in nist_list:
                if mat not in materials:
                    materials.append(mat)
        except Exception as e:
            # Fallback to common materials if getNistMaterialList fails
            print(f"Warning: Could not get full NIST list: {e}")
            nist_materials = [
                'G4_AIR', 'G4_Al', 'G4_Cu', 'G4_Fe', 'G4_Pb', 'G4_W',
                'G4_WATER', 'G4_Galactic', 'G4_CONCRETE', 'G4_PLASTIC_SC_VINYLTOLUENE'
            ]
            for mat in nist_materials:
                if mat not in materials:
                    materials.append(mat)
        
        materials.sort()
        return materials
    
    def add_param_field(self, label, param_name, default_value):
        """Add a parameter input field."""
        frame = ttk.Frame(self.params_container)
        frame.pack(fill=tk.X, pady=3)
        
        ttk.Label(frame, text=label + ":", width=30, anchor=tk.W).pack(side=tk.LEFT)
        var = tk.StringVar(value=default_value)
        ttk.Entry(frame, textvariable=var, width=20).pack(side=tk.LEFT, padx=5)
        
        self.param_vars[param_name] = var
    
    def add_file_selector(self, label, param_name):
        """Add a file selector field."""
        frame = ttk.Frame(self.params_container)
        frame.pack(fill=tk.X, pady=3)
        
        ttk.Label(frame, text=label + ":", width=30, anchor=tk.W).pack(side=tk.TOP, anchor=tk.W)
        
        file_frame = ttk.Frame(frame)
        file_frame.pack(fill=tk.X, pady=3)
        
        var = tk.StringVar(value="")
        entry = ttk.Entry(file_frame, textvariable=var, width=40)
        entry.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        
        def browse_file():
            if "STEP" in label:
                filetypes = [("STEP Files", "*.step *.stp *.STEP *.STP"), ("All Files", "*.*")]
            else:
                filetypes = [("STL Files", "*.stl *.STL"), ("All Files", "*.*")]
            
            filename = filedialog.askopenfilename(title=f"Select {label}", filetypes=filetypes)
            if filename:
                var.set(filename)
        
        ttk.Button(file_frame, text="Browse...", command=browse_file, width=10).pack(side=tk.LEFT, padx=5)
        
        self.param_vars[param_name] = var
    
    def add_option_checkbox(self, label, param_name, default=False):
        """Add a checkbox option."""
        frame = ttk.Frame(self.params_container)
        frame.pack(fill=tk.X, pady=3)
        
        var = tk.BooleanVar(value=default)
        ttk.Checkbutton(frame, text=label, variable=var).pack(side=tk.LEFT, padx=5)
        
        self.param_vars[param_name] = var
    
    def insert_volume(self):
        """Create and insert the volume."""
        registry_state = {
            name: value.copy()
            for name, value in vars(self.registry).items()
            if isinstance(value, (dict, list))
        }
        parent_states = [
            (volume, list(volume.daughterVolumes), dict(volume._daughterVolumesDict))
            for volume in self.registry.logicalVolumeDict.values()
        ]
        try:
            import pyg4ometry.geant4 as g4
            
            
            # Get values
            vol_name = self.name_var.get().strip()
            if not vol_name:
                messagebox.showerror("Error", "Volume name is required")
                return
            
            # Check for name collision
            if vol_name in self.registry.logicalVolumeDict:
                messagebox.showerror("Error", f"Volume '{vol_name}' already exists")
                return
            if f"{vol_name}_solid" in self.registry.solidDict or f"{vol_name}_pv" in self.registry.physicalVolumeDict:
                messagebox.showerror("Error", f"A solid or placement named for '{vol_name}' already exists")
                return
            
            material_name = self.material_var.get()
            if not material_name:
                messagebox.showerror("Error", "Please select a material")
                return
            
            # Get or create material
            if material_name in self.registry.materialDict:
                obj = self.registry.materialDict[material_name]
                # If it's an Element (not Material), we need to create a proper Material
                if isinstance(obj, g4.Element):
                    # This can happen if G4_Si was created as an Element for material composition
                    # Create a proper Material for it
                    if material_name.startswith('G4_'):
                        try:
                            material = g4.MaterialPredefined(material_name, self.registry)
                        except ValueError:
                            messagebox.showerror("Error", f"Failed to create G4 material: {material_name}")
                            return
                    else:
                        messagebox.showerror("Error", f"Material '{material_name}' is an element, not a material")
                        return
                else:
                    material = obj
            elif material_name.startswith('G4_'):
                # Use MaterialPredefined for G4 built-in materials (avoids Material_ prefix)
                try:
                    material = g4.MaterialPredefined(material_name, self.registry)
                except ValueError:
                    messagebox.showerror("Error", f"Failed to create G4 material: {material_name}")
                    return
            else:
                messagebox.showerror(
                    "Error",
                    f"Material '{material_name}' not found in registry or NIST list."
                )
                return
            
            parent_lv = self.registry.logicalVolumeDict[self.parent_var.get()]
            lunit = self.length_unit_var.get()
            
            # Parse parameters
            params = {}
            for name, var in self.param_vars.items():
                if isinstance(var, tk.BooleanVar):
                    params[name] = var.get()
                elif isinstance(var, tk.StringVar):
                    val_str = var.get().strip()
                    if val_str and name not in ['step_file', 'stl_file']:
                        try:
                            params[name] = float(val_str)
                        except ValueError:
                            messagebox.showerror("Error", f"Invalid value for parameter '{name}': {val_str}")
                            return
                    else:
                        params[name] = val_str
            
            # Create solid with selected unit or from CAD file
            shape_type = self.shape_type.get()
            solid_name = f"{vol_name}_solid"
            
            if shape_type == "STEP File":
                # Load STEP file and merge into current registry
                step_file = params.get('step_file', '').strip()
                if not step_file or not Path(step_file).exists():
                    messagebox.showerror("Error", "Please select a valid STEP file")
                    return
                
                use_flat = params.get('use_flat', False)
                lv = self._load_step_as_volume(step_file, vol_name, material, use_flat)
                if not lv:
                    return
                    
            elif shape_type == "STL File":
                # Load STL file and create tessellated solid
                stl_file = params.get('stl_file', '').strip()
                if not stl_file or not Path(stl_file).exists():
                    messagebox.showerror("Error", "Please select a valid STL file")
                    return
                
                lv = self._load_stl_as_volume(stl_file, vol_name, material, lunit, params['center_stl'])
                if not lv:
                    return
            
            elif shape_type == "Box":
                solid = g4.solid.Box(solid_name, params['pX'], params['pY'], params['pZ'], 
                                    self.registry, lunit=lunit)
                lv = g4.LogicalVolume(solid, material, vol_name, self.registry)
                
            elif shape_type == "Sphere":
                solid = g4.solid.Sphere(solid_name, params['pRMin'], params['pRMax'],
                                       params['pSPhi'], params['pDPhi'], params['pSTheta'], params['pDTheta'],
                                       self.registry, lunit=lunit, aunit="deg")
                lv = g4.LogicalVolume(solid, material, vol_name, self.registry)
                
            elif shape_type == "Cylinder" or shape_type == "Tube":
                solid = g4.solid.Tubs(solid_name, params['pRMin'], params['pRMax'], params['pDz'],
                                     params['pSPhi'], params['pDPhi'],
                                     self.registry, lunit=lunit, aunit="deg")
                lv = g4.LogicalVolume(solid, material, vol_name, self.registry)
                
            elif shape_type == "Cone":
                solid = g4.solid.Cons(solid_name, params['pRMin1'], params['pRMax1'],
                                     params['pRMin2'], params['pRMax2'], params['pDz'],
                                     params['pSPhi'], params['pDPhi'],
                                     self.registry, lunit=lunit, aunit="deg")
                lv = g4.LogicalVolume(solid, material, vol_name, self.registry)
                
            elif shape_type == "Torus":
                solid = g4.solid.Torus(solid_name, params['pRMin'], params['pRMax'], params['pRTor'],
                                      params['pSPhi'], params['pDPhi'],
                                      self.registry, lunit=lunit, aunit="deg")
                lv = g4.LogicalVolume(solid, material, vol_name, self.registry)
            else:
                messagebox.showerror("Error", f"Unsupported shape type: {shape_type}")
                return
            
            # Parse position and rotation - convert position to mm (internal unit)
            lunit = self.length_unit_var.get()
            unit_to_mm = {'mm': 1.0, 'cm': 10.0, 'm': 1000.0}
            scale = unit_to_mm.get(lunit, 1.0)
            
            pos = [float(self.pos_x.get()) * scale, 
                   float(self.pos_y.get()) * scale, 
                   float(self.pos_z.get()) * scale]
            rot = [math.radians(float(self.rot_x.get())), math.radians(float(self.rot_y.get())), math.radians(float(self.rot_z.get()))]
            
            # Create physical volume (position is now in mm)
            pv_name = f"{vol_name}_pv"
            pv = g4.PhysicalVolume(rot, pos, lv, pv_name, parent_lv, self.registry)

            # Some pyg4ometry objects/versions don't consistently back-fill both the parent's
            # `daughterVolumes` and `registry.physicalVolumeDict`. Ensure the placement is
            # discoverable for the hierarchy tree and VTK export.
            if pv_name not in self.registry.physicalVolumeDict:
                self.registry.physicalVolumeDict[pv_name] = pv
            if pv not in parent_lv.daughterVolumes:
                parent_lv.add(pv)
            
            self.result = {
                'name': vol_name,
                'placement': pv_name,
                'shape': shape_type,
                'material': material_name
            }
            
            self.dialog.destroy()
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to create volume:\n{str(e)}")
        finally:
            if self.result is None:
                for name, saved in registry_state.items():
                    current = getattr(self.registry, name)
                    if isinstance(current, dict):
                        current.clear()
                        current.update(saved)
                    else:
                        current[:] = saved
                for volume, daughters, daughter_dict in parent_states:
                    volume.daughterVolumes[:] = daughters
                    volume._daughterVolumesDict.clear()
                    volume._daughterVolumesDict.update(daughter_dict)
    
    def _convert_density(self, density, unit):
        """Convert density to g/cm³."""
        conversion = {'g/cm3': 1.0, 'mg/cm3': 1e-3, 'kg/m3': 1e-3}
        return density * conversion.get(unit, 1.0)
    
    def _load_step_as_volume(self, step_file, vol_name, material, use_flat):
        """Tessellate STEP shapes, optionally retaining their assembly hierarchy."""
        import pyg4ometry
        import pyg4ometry.geant4 as g4

        reader = pyg4ometry.pyoce.Reader(step_file)
        labels = reader.freeShapes()
        if labels.Size() == 0:
            raise ValueError("The STEP file contains no free shapes")

        if use_flat:
            solid = g4.solid.TessellatedSolid(f"{vol_name}_solid", None, self.registry)
            for index in range(1, labels.Size() + 1):
                shape = reader.shapeTool.GetShape(labels.Value(index))
                part = pyg4ometry.convert.oceShape_Geant4_Tessellated(
                    f"part_{index}", shape, g4.Registry()
                )
                if part is None:
                    raise ValueError(f"STEP shape {index} contains no tessellatable solid")
                vertices, triangles = part.meshtess
                offset = len(solid.meshtess[0])
                for vertex in vertices:
                    solid.addVertex(vertex)
                for triangle in triangles:
                    solid.addTriangle([offset + vertex for vertex in triangle])
            return g4.LogicalVolume(solid, material, vol_name, self.registry)

        staging = g4.Registry()
        assembly = g4.AssemblyVolume(f"{vol_name}_assembly", staging)
        for index in range(1, labels.Size() + 1):
            label = labels.Value(index)
            name_attribute = pyg4ometry.pyoce.TDataStd.TDataStd_Name()
            found, name_attribute = label.FindAttribute(name_attribute.GetID(), name_attribute)
            if not found:
                raise ValueError(f"STEP shape {index} has no name; use flat tessellation")
            name = f"__gdml_editor_import_root_{index}"
            while pyg4ometry.pyoce.pythonHelpers.findOCCShapeByName(reader.shapeTool, name):
                name += "_"
            name_attribute.Set(pyg4ometry.pyoce.TCollection.TCollection_ExtendedString(name))
            converted = pyg4ometry.convert.oce2Geant4(reader.shapeTool, name, oceName=True)
            # The converter gives some solids and logical volumes the same name;
            # addVolumeRecursive uses one rename table for both categories.
            for number, solid in enumerate(converted.solidDict.values()):
                solid.name = f"{vol_name}_cad_solid_{index}_{number}"
            world = converted.getWorldVolume()
            if not world.daughterVolumes:
                raise ValueError(f"STEP shape {index} contains no convertible volumes")
            for placement in world.daughterVolumes:
                staging.addVolumeRecursive(placement)
                placement.motherVolume = assembly
                assembly.add(placement)

        root = assembly.logicalVolume()
        root.name = vol_name
        root.solid.name = f"{vol_name}_solid"
        for placement in root.daughterVolumes:
            placement.motherVolume = root
        self.registry.addVolumeRecursive(root)
        for volume in staging.logicalVolumeDict.values():
            if isinstance(volume, g4.LogicalVolume):
                volume.material = material
        root.material = material
        return root

    def _load_stl_as_volume(self, stl_file, vol_name, material, lunit, center):
        """Load an ASCII or binary STL, scaling its unitless coordinates to mm."""
        import pyg4ometry.geant4 as g4
        import pyg4ometry.stl as stl

        with open(stl_file, "rb") as stream:
            header = stream.read(84)
        binary = len(header) == 84 and Path(stl_file).stat().st_size == 84 + 50 * struct.unpack("<I", header[80:84])[0]
        reader = stl.Reader(
            stl_file, solidname=f"{vol_name}_solid",
            scale={'mm': 1.0, 'cm': 10.0, 'm': 1000.0}[lunit],
            registry=self.registry, forcebinary=binary,
        )
        if not reader.facet_list:
            raise ValueError("The STL file contains no triangles")
        if center:
            reader.extentCentre()
            reader.solid.meshtess = reader.facet_list
        return g4.LogicalVolume(reader.getSolid(), material, vol_name, self.registry)


class InsertGDMLDialog:
    """Dialog for inserting volumes from an external GDML file."""

    def __init__(self, parent, registry, world_lv):
        self.registry = registry
        self.world_lv = world_lv
        self.result = None

        self.dialog = tk.Toplevel(parent)
        self.dialog.title("Insert GDML File")
        self.dialog.geometry("600x450")
        self.dialog.transient(parent)
        self.dialog.grab_set()

        self.setup_ui()

    def setup_ui(self):
        main_frame = ttk.Frame(self.dialog, padding=10)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # GDML file selector
        file_frame = ttk.Frame(main_frame)
        file_frame.pack(fill=tk.X, pady=5)
        ttk.Label(file_frame, text="GDML File:", width=15).pack(side=tk.LEFT)
        self.file_var = tk.StringVar()
        ttk.Entry(file_frame, textvariable=self.file_var, width=40).pack(side=tk.LEFT, padx=5)

        def browse_file():
            filename = filedialog.askopenfilename(
                title="Select GDML File",
                filetypes=[("GDML Files", "*.gdml"), ("All Files", "*.*")],
            )
            if filename:
                self.file_var.set(filename)

        ttk.Button(file_frame, text="Browse...", command=browse_file, width=10).pack(side=tk.LEFT, padx=5)

        # Optional prefix to avoid name collisions
        prefix_frame = ttk.Frame(main_frame)
        prefix_frame.pack(fill=tk.X, pady=5)
        ttk.Label(prefix_frame, text="Name Prefix:", width=15).pack(side=tk.LEFT)
        self.prefix_var = tk.StringVar(value="import_")
        ttk.Entry(prefix_frame, textvariable=self.prefix_var, width=20).pack(side=tk.LEFT, padx=5)

        # Parent volume selection
        parent_frame = ttk.Frame(main_frame)
        parent_frame.pack(fill=tk.X, pady=5)
        ttk.Label(parent_frame, text="Parent Volume:", width=15).pack(side=tk.LEFT)
        self.parent_var = tk.StringVar(value=self.world_lv.name)
        volumes = list(self.registry.logicalVolumeDict.keys())
        volumes.sort()
        ttk.Combobox(parent_frame, textvariable=self.parent_var, values=volumes, state='readonly', width=28).pack(
            side=tk.LEFT, padx=5
        )

        # Position
        pos_frame = ttk.LabelFrame(main_frame, text="Position (mm)", padding=10)
        pos_frame.pack(fill=tk.X, pady=10)
        pos_grid = ttk.Frame(pos_frame)
        pos_grid.pack()
        ttk.Label(pos_grid, text="X:").grid(row=0, column=0, padx=5)
        self.pos_x = tk.StringVar(value="0")
        ttk.Entry(pos_grid, textvariable=self.pos_x, width=10).grid(row=0, column=1, padx=5)
        ttk.Label(pos_grid, text="Y:").grid(row=0, column=2, padx=5)
        self.pos_y = tk.StringVar(value="0")
        ttk.Entry(pos_grid, textvariable=self.pos_y, width=10).grid(row=0, column=3, padx=5)
        ttk.Label(pos_grid, text="Z:").grid(row=0, column=4, padx=5)
        self.pos_z = tk.StringVar(value="0")
        ttk.Entry(pos_grid, textvariable=self.pos_z, width=10).grid(row=0, column=5, padx=5)

        # Rotation
        rot_frame = ttk.LabelFrame(main_frame, text="Rotation (degrees)", padding=10)
        rot_frame.pack(fill=tk.X, pady=10)
        rot_grid = ttk.Frame(rot_frame)
        rot_grid.pack()
        ttk.Label(rot_grid, text="X:").grid(row=0, column=0, padx=5)
        self.rot_x = tk.StringVar(value="0")
        ttk.Entry(rot_grid, textvariable=self.rot_x, width=10).grid(row=0, column=1, padx=5)
        ttk.Label(rot_grid, text="Y:").grid(row=0, column=2, padx=5)
        self.rot_y = tk.StringVar(value="0")
        ttk.Entry(rot_grid, textvariable=self.rot_y, width=10).grid(row=0, column=3, padx=5)
        ttk.Label(rot_grid, text="Z:").grid(row=0, column=4, padx=5)
        self.rot_z = tk.StringVar(value="0")
        ttk.Entry(rot_grid, textvariable=self.rot_z, width=10).grid(row=0, column=5, padx=5)

        # Buttons
        ttk.Separator(main_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)
        button_frame = ttk.Frame(main_frame)
        button_frame.pack(fill=tk.X)
        ttk.Button(button_frame, text="Cancel", command=self.dialog.destroy).pack(side=tk.RIGHT, padx=5)
        ttk.Button(button_frame, text="Insert", command=self.insert_gdml).pack(side=tk.RIGHT, padx=5)

    def insert_gdml(self):
        """Load and insert the selected GDML file into the current registry."""
        filename = self.file_var.get().strip()
        if not filename:
            messagebox.showerror("Error", "Please select a GDML file")
            return

        try:
            import pyg4ometry.gdml as gdml
            import pyg4ometry.geant4 as g4

            reader = gdml.Reader(filename)
            ext_reg = reader.getRegistry()
            ext_world = ext_reg.getWorldVolume()

            prefix = (self.prefix_var.get() or "").strip()
            if prefix:
                # Rename logical volumes to avoid collisions
                renamed = {}
                for name, lv in list(ext_reg.logicalVolumeDict.items()):
                    new_name = f"{prefix}{name}"
                    lv.name = new_name
                    renamed[new_name] = lv
                ext_reg.logicalVolumeDict = renamed

                # Rename world to match
                ext_world.name = f"{prefix}{ext_world.name}"

            # Check for name collisions
            collisions = set(ext_reg.logicalVolumeDict.keys()).intersection(self.registry.logicalVolumeDict.keys())
            if collisions:
                messagebox.showerror(
                    "Error",
                    "Name collisions detected. Use a prefix to avoid conflicts.\n"
                    + ", ".join(sorted(list(collisions))[:10]),
                )
                return

            # Add volumes recursively
            self.registry.addVolumeRecursive(ext_world)

            # Place the imported world in the chosen parent
            parent_lv = self.registry.logicalVolumeDict.get(self.parent_var.get())
            if parent_lv is None:
                messagebox.showerror("Error", "Parent volume not found")
                return

            pos = [float(self.pos_x.get()), float(self.pos_y.get()), float(self.pos_z.get())]
            rot = [float(self.rot_x.get()), float(self.rot_y.get()), float(self.rot_z.get())]

            pv_name = f"{ext_world.name}_pv"
            cnt = 1
            while pv_name in self.registry.physicalVolumeDict:
                pv_name = f"{ext_world.name}_pv_{cnt}"
                cnt += 1

            new_pv = g4.PhysicalVolume(rot, pos, ext_world, pv_name, parent_lv, self.registry)
            self.registry.physicalVolumeDict[pv_name] = new_pv

            if new_pv not in parent_lv.daughterVolumes:
                parent_lv.daughterVolumes.append(new_pv)

            self.result = {'name': ext_world.name, 'placement': pv_name}
            self.dialog.destroy()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to insert GDML:\n{str(e)}")


class GDMLEditorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("GDML Geometry Editor")
        self.root.geometry("1200x800")
        
        self.gdml_file = None
        self.registry = None
        self.world_lv = None
        self.modified = False
        
        # VTK viewer tracking
        self.viewer_temp_file = None
        self.viewer_process = None
        
        self.setup_ui()
        
    def setup_ui(self):
        """Create the user interface."""
        # Menu bar
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)
        
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="New", command=self.new_gdml)
        file_menu.add_command(label="Open GDML...", command=self.open_gdml)
        file_menu.add_command(label="Save", command=self.save_gdml, state=tk.DISABLED)
        file_menu.add_command(label="Save As...", command=self.save_as_gdml, state=tk.DISABLED)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.exit_editor)
        self.root.protocol("WM_DELETE_WINDOW", self.exit_editor)
        
        view_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="View", menu=view_menu)
        view_menu.add_command(label="View in VTK", command=self.view_in_vtk, state=tk.DISABLED)
        view_menu.add_command(label="View in VTK (separate window)",
                              command=lambda: self.view_in_vtk(embed=False), state=tk.DISABLED)

        materials_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Materials", menu=materials_menu)
        materials_menu.add_command(label="Define New Material...", command=self.define_new_material)
        materials_menu.add_command(label="Manage User Materials...", command=self.manage_user_materials)
        
        # Edit menu
        edit_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Edit", menu=edit_menu)
        edit_menu.add_command(label="Insert Volume...", command=self.insert_volume, state=tk.DISABLED)
        edit_menu.add_command(label="Insert from GDML...", command=self.insert_gdml, state=tk.DISABLED)
        edit_menu.add_command(label="Delete Volume...", command=self.delete_volume, state=tk.DISABLED)
        
        # Tools menu
        tools_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Tools", menu=tools_menu)
        tools_menu.add_command(label="Check Overlaps...", command=self.check_overlaps, state=tk.DISABLED)
        
        self.file_menu = file_menu
        self.view_menu = view_menu
        self.edit_menu = edit_menu
        self.tools_menu = tools_menu
        self.materials_menu = materials_menu
        
        # Main container with paned window
        ttk.Style(self.root).configure("Sash", sashthickness=10, sashrelief=tk.RAISED)
        main_paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_paned.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Left panel - geometry structure
        left_frame = ttk.Frame(main_paned)
        main_paned.add(left_frame, weight=1)
        
        # Right panel - tabs for the embedded VTK viewer and the volume/placement properties
        self.left_notebook = ttk.Notebook(main_paned)
        main_paned.add(self.left_notebook, weight=2)
        self.viewer_tab = ttk.Frame(self.left_notebook)
        self.left_notebook.add(self.viewer_tab, text="VTK Viewer")
        self.viewer_host = tk.Frame(self.viewer_tab, bg="white")
        self.viewer_host.pack(fill=tk.BOTH, expand=True)
        self.viewer_placeholder = ttk.Label(
            self.viewer_host, text="Open View \u2192 View in VTK to show the geometry here\n(View in VTK (separate window) detaches it).",
            background="white", anchor=tk.CENTER
        )
        self.viewer_placeholder.pack(expand=True)
        self.viewer_embedded = False
        self._viewer_resize_job = None
        self.viewer_host.bind("<Configure>", self._on_viewer_host_resize)
        
        ttk.Label(left_frame, text="Geometry Structure", font=('TkDefaultFont', 10, 'bold')).pack(pady=(5, 0))
        self.model_file_var = tk.StringVar(value="Model: (none)")
        ttk.Label(left_frame, textvariable=self.model_file_var).pack(pady=(0, 5))
        
        # Search box
        search_frame = ttk.Frame(left_frame)
        search_frame.pack(fill=tk.X, padx=5, pady=5)
        ttk.Label(search_frame, text="Search:").pack(side=tk.LEFT)
        self.search_var = tk.StringVar()
        self.search_var.trace('w', self.filter_volumes)
        ttk.Entry(search_frame, textvariable=self.search_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        
        # Volume list with scrollbar
        tree_frame = ttk.Frame(left_frame)
        tree_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        scrollbar = ttk.Scrollbar(tree_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.volume_tree = ttk.Treeview(tree_frame, yscrollcommand=scrollbar.set,
                                        columns=('copy', 'logical'), selectmode='browse')
        self.volume_tree.heading('#0', text='Volume')
        self.volume_tree.heading('copy', text='Copy')
        self.volume_tree.heading('logical', text='Logical volume')
        self.volume_tree.column('#0', width=150)
        self.volume_tree.column('copy', width=55, stretch=False)
        self.volume_tree.column('logical', width=130)
        self.volume_rows = {}
        self.volume_visibility_paths = {}
        self.placement_occurrences = {}
        self.volume_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.volume_tree.yview)
        
        self.volume_tree.bind('<<TreeviewSelect>>', self.on_volume_select)

        self.structure_menu = tk.Menu(self.volume_tree, tearoff=0)
        self.structure_menu.add_command(label="Hide in VTK viewer (with daughters)",
                                        command=lambda: self.send_viewer_visibility("hide"))
        self.structure_menu.add_command(label="Show in VTK viewer (with daughters)",
                                        command=lambda: self.send_viewer_visibility("show"))
        self.structure_menu.add_command(label="Show all hidden in VTK viewer",
                                        command=lambda: self.send_viewer_visibility("show_all"))
        for sequence in ("<Button-3>", "<Button-2>" if sys.platform == "darwin" else "<Control-Button-1>"):
            self.volume_tree.bind(sequence, self.show_structure_menu)
        
        # Properties tab
        right_frame = ttk.Frame(self.left_notebook)
        self.left_notebook.add(right_frame, text="Volumes & Placements")
        self.left_notebook.select(right_frame)
        
        properties = ttk.PanedWindow(right_frame, orient=tk.VERTICAL)
        properties.pack(fill=tk.BOTH, expand=True)
        logical_tab = ttk.Frame(properties)
        physical_tab = ttk.Frame(properties)
        properties.add(logical_tab, weight=1)
        properties.add(physical_tab, weight=1)
        
        # Properties display
        prop_frame = ttk.LabelFrame(logical_tab, text="Logical Volume Definition", padding=10)
        prop_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Volume name
        name_frame = ttk.Frame(prop_frame)
        name_frame.pack(fill=tk.X, pady=5)
        ttk.Label(name_frame, text="Volume Name:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.volume_name_var = tk.StringVar(value="")
        self.volume_name_entry = ttk.Entry(name_frame, textvariable=self.volume_name_var)
        self.volume_name_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.rename_button = ttk.Button(name_frame, text="Rename", command=self.rename_selected_volume, state=tk.DISABLED)
        self.rename_button.pack(side=tk.LEFT)
        
        # Volume type
        type_frame = ttk.Frame(prop_frame)
        type_frame.pack(fill=tk.X, pady=5)
        ttk.Label(type_frame, text="Type:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.volume_type_label = ttk.Label(type_frame, text="")
        self.volume_type_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        # Current material
        mat_frame = ttk.Frame(prop_frame)
        mat_frame.pack(fill=tk.X, pady=5)
        ttk.Label(mat_frame, text="Material:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.volume_material_var = tk.StringVar(value="")
        self.volume_material_combo = ttk.Combobox(mat_frame, textvariable=self.volume_material_var, state='readonly')
        self.volume_material_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.apply_material_button = ttk.Button(mat_frame, text="Apply", command=self.apply_selected_material, state=tk.DISABLED)
        self.apply_material_button.pack(side=tk.LEFT)

        colour_frame = ttk.Frame(prop_frame)
        colour_frame.pack(fill=tk.X, pady=5)
        ttk.Label(colour_frame, text="Color:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.volume_colour_var = tk.StringVar(value="")
        ttk.Label(colour_frame, textvariable=self.volume_colour_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.choose_colour_button = ttk.Button(
            colour_frame, text="Choose...", command=self.choose_volume_colour, state=tk.DISABLED
        )
        self.choose_colour_button.pack(side=tk.LEFT)

        self.edit_solid_button = ttk.Button(
            prop_frame, text="Edit Solid Parameters...", command=self.edit_selected_solid, state=tk.DISABLED
        )
        self.edit_solid_button.pack(anchor=tk.W, pady=5)
        
        # Additional info
        info_frame = ttk.LabelFrame(prop_frame, text="Solid Parameters", padding=10)
        info_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        self.info_text = tk.Text(info_frame, height=10, wrap=tk.WORD, state=tk.DISABLED)
        self.info_text.pack(fill=tk.BOTH, expand=True)
        info_scroll = ttk.Scrollbar(info_frame, command=self.info_text.yview)
        info_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.info_text.config(yscrollcommand=info_scroll.set)

        self._setup_physical_panel(physical_tab)
        
        # Status bar
        self.status_var = tk.StringVar(value="Ready. Create or open a GDML file to begin.")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        # Initialize dropdown values (will populate after a GDML is loaded)
        self._cached_nist_materials = None
        self.user_material_db = UserMaterialDatabase()

    def _setup_physical_panel(self, tab):
        frame = ttk.LabelFrame(tab, text="Placement Properties", padding=8)
        frame.pack(fill=tk.BOTH, expand=True)
        self.physical_notice = tk.StringVar(value="Select a placement.")
        ttk.Label(frame, textvariable=self.physical_notice).pack(anchor=tk.W)
        form = ttk.Frame(frame)
        form.pack(fill=tk.X, pady=5)
        self.physical_vars = {}
        self.physical_entries = []
        for row, (key, label) in enumerate((
            ("name", "Name"), ("mother", "Parent"), ("child", "Logical volume"),
            ("copy", "Copy number"),
        )):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky=tk.W, pady=2)
            var = self.physical_vars[key] = tk.StringVar()
            if key in ("mother", "child"):
                widget = ttk.Combobox(form, textvariable=var, state="disabled")
                setattr(self, f"physical_{key}_combo", widget)
            else:
                widget = ttk.Entry(form, textvariable=var)
                self.physical_entries.append(widget)
            widget.grid(row=row, column=1, columnspan=3, sticky=tk.EW, padx=5)
        self.physical_units = {}
        for row, kind in enumerate(("position", "rotation"), start=4):
            unit = self.physical_units[kind] = tk.StringVar()
            ttk.Label(form, textvariable=unit).grid(row=row, column=0, sticky=tk.W)
            self.physical_vars[kind] = [tk.StringVar() for _ in range(3)]
            for col, var in enumerate(self.physical_vars[kind], start=1):
                entry = ttk.Entry(form, textvariable=var, width=10)
                entry.grid(row=row, column=col, padx=2)
                self.physical_entries.append(entry)
        self.physical_scale_var = tk.StringVar(value="Scale: not set")
        ttk.Label(form, textvariable=self.physical_scale_var).grid(
            row=6, column=0, columnspan=4, sticky=tk.W
        )
        buttons = ttk.Frame(frame)
        buttons.pack(fill=tk.X, pady=5)
        self.physical_new_button = ttk.Button(buttons, text="New", command=self.new_physical_volume, state=tk.DISABLED)
        self.physical_new_button.pack(side=tk.LEFT, padx=2)
        self.physical_apply_button = ttk.Button(buttons, text="Apply", command=self.apply_physical_volume, state=tk.DISABLED)
        self.physical_apply_button.pack(side=tk.LEFT, padx=2)
        self.physical_remove_button = ttk.Button(buttons, text="Remove", command=self.remove_selected_physical_volume, state=tk.DISABLED)
        self.physical_remove_button.pack(side=tk.LEFT, padx=2)
        self.physical_editing = None
        self.physical_creating = False
        self._displayed_selection = None

    def clear_physical_properties(self):
        self.physical_editing = None
        self.physical_creating = False
        self.physical_apply_button.config(state=tk.DISABLED)
        self.physical_remove_button.config(state=tk.DISABLED)
        self.physical_new_button.config(state=tk.NORMAL if self.registry else tk.DISABLED)
        for entry in self.physical_entries:
            entry.config(state="disabled")
        for var in (self.physical_vars["name"], self.physical_vars["mother"],
                    self.physical_vars["child"], self.physical_vars["copy"]):
            var.set("")
        for kind in ("position", "rotation"):
            self.physical_units[kind].set(kind.capitalize())
            for var in self.physical_vars[kind]:
                var.set("")
        self.physical_scale_var.set("Scale: not set")
        self.physical_mother_combo.config(state="disabled")
        self.physical_child_combo.config(state="disabled")

    def show_physical_properties(self, pv, copy_index):
        self.clear_physical_properties()
        if pv is None:
            self.physical_notice.set("World or unplaced logical volume: no placement.")
            return
        is_placement = pv.type == "placement"
        self.physical_notice.set(
            "Editing this placement affects every instance of its parent logical volume."
            if is_placement else f"{pv.type.capitalize()} copy: read-only."
        )
        self.physical_editing = pv.name if is_placement else None
        copy = copy_index
        if is_placement:
            multiple = self.placement_occurrences.get(pv.name, 1) > 1
            copy = (copy_index or 0) if multiple else pv.copyNumber
        for key, value in (("name", pv.name), ("mother", pv.motherVolume.name),
                           ("child", pv.logicalVolume.name), ("copy", str(copy))):
            self.physical_vars[key].set(value)
        transform_index = copy_index
        if pv.type == "replica":
            from pyg4ometry.gdml.Defines import evaluateToFloat

            count = int(evaluateToFloat(self.registry, pv.nreplicas))
            transform_index *= len(pv.transforms) // count
        for kind in ("position", "rotation"):
            vector = getattr(pv, kind) if is_placement else pv.transforms[transform_index][
                1 if kind == "position" else 0
            ]
            if is_placement or hasattr(vector, "unit"):
                unit = vector.unit
                values = [solid_parameter_text(getattr(vector, axis), self.registry) for axis in "xyz"]
            else:
                unit = "mm" if kind == "position" else "rad"
                values = [str(value) for value in vector]
            self.physical_units[kind].set(f"{kind.capitalize()} ({unit})")
            for var, value in zip(self.physical_vars[kind], values):
                var.set(value)
        scale = getattr(pv, "scale", None) if is_placement else None
        self.physical_scale_var.set(
            "Scale: " + (", ".join(solid_parameter_text(getattr(scale, axis), self.registry)
                                    for axis in "xyz") if scale is not None else "not set")
        )
        self.physical_mother_combo.config(state="disabled")
        self.physical_child_combo.config(state="disabled")
        if is_placement:
            for entry in self.physical_entries:
                entry.config(state="normal")
            self.physical_apply_button.config(state=tk.NORMAL, text="Apply")
            self.physical_remove_button.config(state=tk.NORMAL)

    def new_physical_volume(self):
        if not self.registry:
            return
        self.physical_editing = None
        self.physical_creating = True
        self.physical_notice.set("Create a new placement.")
        for entry in self.physical_entries:
            entry.config(state="normal")
        names = sorted(self.registry.logicalVolumeDict)
        for combo in (self.physical_mother_combo, self.physical_child_combo):
            combo.config(values=names, state="readonly")
        self.physical_vars["name"].set("")
        self.physical_vars["mother"].set(self.world_lv.name)
        self.physical_vars["child"].set("")
        self.physical_vars["copy"].set("0")
        for kind, unit in (("position", "mm"), ("rotation", "rad")):
            self.physical_units[kind].set(f"{kind.capitalize()} ({unit})")
            for var in self.physical_vars[kind]:
                var.set("0")
        self.physical_scale_var.set("Scale: not set")
        self.physical_apply_button.config(state=tk.NORMAL, text="Insert")
        self.physical_remove_button.config(state=tk.DISABLED)

    def apply_physical_volume(self):
        if not self.registry:
            return
        try:
            name = self.physical_vars["name"].get().strip()
            copy_number = int(self.physical_vars["copy"].get().strip())
            values = {kind: [var.get() for var in self.physical_vars[kind]]
                      for kind in ("position", "rotation")}
            if self.physical_creating:
                mother = self.registry.logicalVolumeDict.get(self.physical_vars["mother"].get())
                child = self.registry.logicalVolumeDict.get(self.physical_vars["child"].get())
                if mother is None or child is None:
                    raise ValueError("Select a parent and logical volume")
                insert_physical_volume(self.registry, name, mother, child, values,
                                       {"position": "mm", "rotation": "rad"}, copy_number)
                changed = True
            elif self.physical_editing:
                pv = self.registry.physicalVolumeDict[self.physical_editing]
                changed = edit_physical_volume(self.registry, pv, name, values, copy_number)
            else:
                return
        except (ValueError, KeyError) as exc:
            messagebox.showerror("Invalid placement", str(exc), parent=self.root)
            return
        if changed:
            self.modified = True
            self.status_var.set(f"Updated physical volume: {name}")
            self.search_var.set("")
            self.refresh_volume_tree(select=("pv", name, None))
            self._update_viewer()

    def remove_selected_physical_volume(self):
        if not self.registry or not self.physical_editing:
            return
        pv = self.registry.physicalVolumeDict[self.physical_editing]
        try:
            placements, logical_volumes = plan_physical_volume_removal(self.registry, pv)
        except ValueError as exc:
            messagebox.showerror("Cannot remove placement", str(exc), parent=self.root)
            return
        detail = "The logical volume is retained because it has other placements."
        if logical_volumes:
            names = ", ".join(volume.name for volume in logical_volumes)
            detail = (f"This also removes {len(logical_volumes)} unplaced logical volume(s): {names}."
                      f"\nTotal placements removed: {len(placements)}.")
        if not messagebox.askyesno(
            "Remove placement", f"Remove physical volume '{pv.name}'?\n\n"
            f"{detail}", parent=self.root
        ):
            return
        name = pv.name
        try:
            remove_physical_volume(self.registry, pv)
        except ValueError as exc:
            messagebox.showerror("Cannot remove placement", str(exc), parent=self.root)
            return
        self.modified = True
        self.status_var.set(f"Removed physical volume: {name}")
        self.refresh_volume_tree(select=("world", None, None))
        self._update_viewer()

    def update_user_material_list(self):
        """Refresh material choices after the user database changes."""
        self._update_volume_material_dropdown()

    def define_new_material(self):
        dialog = MaterialDefinitionDialog(self.root, self.user_material_db)
        self.root.wait_window(dialog.dialog)
        if dialog.result:
            self.update_user_material_list()

    def manage_user_materials(self):
        dialog = MaterialManagementDialog(self.root, self.user_material_db, self)
        self.root.wait_window(dialog.dialog)
        self.update_user_material_list()
        
    def _confirm_discard_changes(self):
        return not self.modified or messagebox.askyesno(
            "Unsaved changes", "Discard unsaved changes?", parent=self.root
        )

    def exit_editor(self):
        if self._confirm_discard_changes():
            if self.viewer_embedded and self.viewer_running():
                self.viewer_process.terminate()
            self.root.quit()

    def _enable_geometry_actions(self):
        self.file_menu.entryconfig("Save", state=tk.NORMAL)
        self.file_menu.entryconfig("Save As...", state=tk.NORMAL)
        self.view_menu.entryconfig("View in VTK", state=tk.NORMAL)
        self.view_menu.entryconfig("View in VTK (separate window)", state=tk.NORMAL)
        self.edit_menu.entryconfig("Insert Volume...", state=tk.NORMAL)
        self.edit_menu.entryconfig("Insert from GDML...", state=tk.NORMAL)
        self.edit_menu.entryconfig("Delete Volume...", state=tk.NORMAL)
        self.tools_menu.entryconfig("Check Overlaps...", state=tk.NORMAL)

    def new_gdml(self):
        """Create an untitled geometry containing only a default world."""
        if not self._confirm_discard_changes():
            return
        try:
            import pyg4ometry.geant4 as g4

            registry = g4.Registry()
            solid = g4.solid.Box("world_solid", 1000, 1000, 1000, registry, lunit="mm")
            world = g4.LogicalVolume(solid, "G4_AIR", "world", registry)
            registry.setWorld(world)
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to create new geometry:\n{exc}", parent=self.root)
            return

        self.registry = registry
        self.world_lv = world
        self.gdml_file = None
        self.modified = True
        self.search_var.set("")
        self.populate_volume_tree(select=("world", None, None))
        self.update_material_list()
        self._enable_geometry_actions()
        self.status_var.set("New geometry (unsaved)")
        self._update_viewer()

    def open_gdml(self):
        """Open a GDML file using pyg4ometry Reader."""
        filename = filedialog.askopenfilename(
            title="Open GDML File",
            filetypes=[("GDML Files", "*.gdml"), ("All Files", "*.*")]
        )
        
        if not filename:
            return
        if not self._confirm_discard_changes():
            return
        self._load_gdml_file(filename)
    
    def _load_gdml_file(self, filename):
        """Internal method to load a GDML file."""
        self.status_var.set(f"Loading {filename}...")
        self.root.update()
        
        try:
            import pyg4ometry.gdml as gdml
            # Use pyg4ometry's GDML reader
            reader = gdml.Reader(filename)
            self.registry = reader.getRegistry()
            
            self.world_lv = self.registry.getWorldVolume()
            self.gdml_file = filename
            self.modified = False
            
            # Update UI
            self.search_var.set("")
            self.populate_volume_tree(select=("world", None, None))
            self.update_material_list()
            
            self._enable_geometry_actions()
            
            self.status_var.set(f"Loaded: {Path(filename).name}")
            messagebox.showinfo("Success", f"Successfully loaded {Path(filename).name}")
            
            # Update viewer if running
            self._update_viewer()
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load GDML file:\n{str(e)}")
            self.status_var.set("Error loading file")
            
    def populate_volume_tree(self, select=None):
        """Show placements as a Mother -> daughters hierarchy, one row per instance."""
        from pyg4ometry.gdml.Defines import evaluateToFloat

        old_selection = self.volume_tree.selection()
        previous = select or (self.volume_rows.get(old_selection[0]) if old_selection else None)
        self.volume_tree.delete(*self.volume_tree.get_children())
        self.volume_rows.clear()
        self.volume_visibility_paths.clear()
        self.placement_occurrences = {}
        self.clear_physical_properties()
        self.update_model_label()
        if not self.registry:
            return

        self.world_lv = self.registry.getWorldVolume()
        search = self.search_var.get().strip().lower()
        occurrences = {}
        reached = set()

        def build(lv, path, instance_path):
            nodes = []
            reached.add(lv.name)
            for pv in getattr(lv, "daughterVolumes", ()):
                child = pv.logicalVolume
                reached.add(child.name)
                below = () if child.name in path else path + (child.name,)
                if pv.type == "placement":
                    instance = occurrences.get(pv.name, 0)
                    occurrences[pv.name] = instance + 1
                    child_path = instance_path + ((pv.name, 0),) if instance_path is not None else None
                    nodes.append({"key": ("pv", pv.name, instance or None), "pv": pv, "instance": instance,
                                  "viewer_path": child_path,
                                  "label": pv.name, "logical": child.name,
                                  "children": build(child, below, child_path) if below else []})
                    continue
                count = len(pv.transforms)
                if pv.type == "replica":
                    count = min(count, int(evaluateToFloat(self.registry, pv.nreplicas)))
                for index in range(count):
                    child_path = instance_path + ((pv.name, index),) if instance_path is not None else None
                    nodes.append({"key": ("pv", pv.name, index), "pv": None, "copy": index,
                                  "viewer_path": child_path,
                                  "label": f"{pv.name} ({pv.type})", "logical": child.name,
                                  "children": build(child, below, child_path) if below else []})
            return nodes

        roots = [{"key": ("world", None, None), "pv": None, "copy": "",
                  "viewer_path": (),
                  "label": f"{self.world_lv.name} (world)", "logical": self.world_lv.name,
                  "children": build(self.world_lv, (self.world_lv.name,), ())}]
        children_of_pv = {pv.logicalVolume.name for pv in self.registry.physicalVolumeDict.values()}
        for name in sorted(set(self.registry.logicalVolumeDict) - reached - children_of_pv):
            lv = self.registry.logicalVolumeDict[name]
            roots.append({"key": ("logical", name, None), "pv": None, "copy": "",
                          "viewer_path": None,
                          "label": f"{name} (unplaced)", "logical": name,
                          "children": build(lv, (name,), None)})
        self.placement_occurrences = occurrences

        def collect_paths(node):
            paths = [node["viewer_path"]] if node["viewer_path"] is not None else []
            for child in node["children"]:
                paths.extend(collect_paths(child))
            node["subtree_paths"] = paths
            return paths

        for root in roots:
            collect_paths(root)

        def copy_of(node):
            pv = node["pv"]
            if pv is None:
                return node["copy"]
            return node["instance"] if occurrences[pv.name] > 1 else pv.copyNumber

        def matches(node):
            values = (node["label"], copy_of(node), node["logical"])
            return not search or any(search in str(value).lower() for value in values)

        def keep(node):
            node["children"] = [child for child in node["children"] if keep(child)]
            return matches(node) or bool(node["children"])

        def insert(node, parent_iid):
            iid = f"row{len(self.volume_rows)}"
            self.volume_rows[iid] = node["key"]
            self.volume_visibility_paths[iid] = node["subtree_paths"]
            self.volume_tree.insert(parent_iid, tk.END, iid=iid, text=node["label"], open=True,
                                    values=(copy_of(node), node["logical"]))
            for child in node["children"]:
                insert(child, iid)

        for root in roots:
            if keep(root):
                insert(root, "")

        selected = next((iid for iid, key in self.volume_rows.items() if key == previous), None)
        if selected is not None:
            self.volume_tree.selection_set(selected)
            self.volume_tree.see(selected)
            self.on_volume_select(None)
        elif not self.volume_tree.selection():
            self.clear_logical_properties()

    def can_embed_viewer(self):
        return sys.platform.startswith("linux") and bool(os.environ.get("DISPLAY"))

    def _on_viewer_host_resize(self, event):
        if not (self.viewer_embedded and self.viewer_running()):
            return
        if self._viewer_resize_job is not None:
            self.root.after_cancel(self._viewer_resize_job)
        self._viewer_resize_job = self.root.after(80, self._send_viewer_size)

    def _send_viewer_size(self):
        self._viewer_resize_job = None
        if self.viewer_embedded and self.viewer_running():
            self._write_viewer_command({"action": "resize", "width": max(self.viewer_host.winfo_width(), 50),
                                        "height": max(self.viewer_host.winfo_height(), 50)})

    def _write_viewer_command(self, command):
        import json

        with open(self.viewer_temp_file + ".viewcmd", "a", encoding="utf-8") as handle:
            handle.write(json.dumps(command) + "\n")

    def viewer_running(self):
        return bool(self.viewer_process and self.viewer_process.poll() is None and self.viewer_temp_file)

    def show_structure_menu(self, event):
        iid = self.volume_tree.identify_row(event.y)
        if iid:
            self.volume_tree.selection_set(iid)
        running = self.viewer_running()
        for index in range(3):
            self.structure_menu.entryconfig(index, state=tk.NORMAL if running else tk.DISABLED)
        try:
            self.structure_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.structure_menu.grab_release()
        return "break"

    def selected_placement_paths(self):
        """Instance paths of the selected row and everything below it."""
        selection = self.volume_tree.selection()
        if not selection:
            return []
        return self.volume_visibility_paths[selection[0]]

    def send_viewer_visibility(self, action):
        """Ask the running VTK viewer to hide or show placements."""
        if not self.viewer_running():
            self.status_var.set("VTK viewer is not running")
            return
        command = {"action": action}
        if action != "show_all":
            command["paths"] = self.selected_placement_paths()
            if not command["paths"]:
                return
        self._write_viewer_command(command)
        self.status_var.set(f"VTK viewer: {action.replace('_', ' ')}")

    def update_model_label(self):
        name = Path(self.gdml_file).name if self.gdml_file else "(unsaved geometry)"
        self.model_file_var.set(f"Model: {name}")

    def refresh_volume_tree(self, select=None):
        self.populate_volume_tree(select=select)
    
    def filter_volumes(self, *args):
        """Filter volumes based on search text."""
        if not self.registry or not self.world_lv:
            return
        
        self.populate_volume_tree()
    
    def update_material_list(self):
        """Update the material dropdown list."""
        if not self.registry:
            return

        self._update_volume_material_dropdown()

    def _get_all_available_materials(self):
        """Return combined list of materials: existing registry + all G4/NIST."""
        if not self.registry:
            return []

        materials = set(getattr(self.registry, 'materialDict', {}).keys())

        # Cache the NIST list to avoid recomputing on every selection.
        if self._cached_nist_materials is None:
            try:
                import pyg4ometry.geant4 as g4
                self._cached_nist_materials = list(g4.getNistMaterialList())
            except Exception:
                self._cached_nist_materials = []
        materials.update(self._cached_nist_materials)
        materials.update(self.user_material_db.list_materials())

        return sorted(materials, key=lambda s: s.lower())

    def _update_volume_material_dropdown(self):
        """Refresh the material dropdown used in the Volume Properties panel."""
        if not self.registry:
            return
        values = self._get_all_available_materials()
        self.volume_material_combo['values'] = values

    def _ensure_material_in_registry(self, material_name):
        """Return a material object, creating it if needed."""
        import pyg4ometry.geant4 as g4

        if not self.registry:
            raise ValueError("No registry loaded")

        if material_name in self.registry.materialDict:
            obj = self.registry.materialDict[material_name]
            # If it's an Element (not Material), create a proper Material for it
            if isinstance(obj, g4.Element):
                # This can happen if G4_Si was created as an Element for material composition
                # Create a proper Material for it
                if material_name.startswith('G4_'):
                    try:
                        mat = g4.MaterialPredefined(material_name, self.registry)
                        return mat
                    except ValueError:
                        raise ValueError(f"Material '{material_name}' exists only as Element, cannot use as material")
                else:
                    raise ValueError(f"'{material_name}' is an element, not a material")
            return obj

        if material_name.startswith('G4_'):
            # Use MaterialPredefined for NIST/G4 built-in materials
            # This avoids the Material_ prefix and doesn't define them in GDML
            try:
                mat = g4.MaterialPredefined(material_name, self.registry)
                # MaterialPredefined automatically adds to registry
                return mat
            except ValueError:
                pass

        material_data = self.user_material_db.get_material(material_name)
        if material_data:
            return self._create_user_material(material_name, material_data)

        raise ValueError(f"Unknown material '{material_name}'")

    def _create_user_material(self, name, data):
        """Create a saved user material in the loaded pyg4ometry registry."""
        import inspect
        import pyg4ometry.geant4 as g4

        density = float(data["density"])
        density *= {"g/cm3": 1.0, "mg/cm3": 1e-3, "kg/m3": 1e-3}.get(data.get("density_unit", "g/cm3"), 1.0)
        components = data["composition"]
        if isinstance(components, str):
            parsed = _parse_compound_formula(components)
            if parsed is None:
                raise ValueError(f"Invalid molecular formula for material '{name}'")
            components = list(parsed.items())
            number_of_components = len(components)
        else:
            number_of_components = len(components)

        signature = inspect.signature(g4.MaterialCompound)
        kwargs = {}
        for key, value in (("name", name), ("density", density), ("number_of_components", number_of_components), ("registry", self.registry), ("state", data.get("state", "solid"))):
            if key in signature.parameters:
                kwargs[key] = value
        material = g4.MaterialCompound(**kwargs)
        for item in components:
            symbol, value = (item if isinstance(item, tuple) else (item["element"], item["fraction"]))
            element = g4.nist_element_2geant4Element(f"G4_{symbol}", self.registry)
            if isinstance(data["composition"], str):
                material.add_element_natoms(element, value)
            else:
                material.add_element_massfraction(element, value)
        self.registry.materialDict[name] = material
        return material

    def apply_selected_material(self):
        """Apply the selected material from the Volume Properties dropdown."""
        selection = self.volume_tree.selection()
        if not selection:
            messagebox.showwarning("No Selection", "Please select a volume first")
            return

        lv = self.selected_logical_volume()
        volume_name = lv.name if lv else ""
        if not lv or not hasattr(lv, 'material'):
            messagebox.showerror("Error", "Selected volume cannot have material changed")
            return

        new_material = (self.volume_material_var.get() or "").strip()
        if not new_material:
            messagebox.showwarning("No Material", "Please select a material")
            return

        try:
            mat = self._ensure_material_in_registry(new_material)
        except Exception as e:
            messagebox.showerror("Error", f"Failed to set material '{new_material}':\n{e}")
            return

        old_material = lv.material.name if hasattr(lv.material, 'name') else str(lv.material)
        try:
            lv.material = mat
        except Exception as e:
            # Log and attempt safe fallback: ensure material registered and set registry on material
            # Try to ensure material has registry and retry
            try:
                if hasattr(mat, 'set_registry'):
                    try:
                        mat.set_registry(self.registry)
                    except TypeError:
                        try:
                            mat.set_registry(self.registry, dontWarnIfAlreadyAdded=True)
                        except Exception:
                            pass
                if new_material in getattr(self.registry, 'materialDict', {}):
                    lv.material = self.registry.materialDict[new_material]
                    self.modified = True
                    self.status_var.set(f"✓ Changed {volume_name}: {old_material} → {new_material} (fallback)")
                else:
                    raise
            except Exception as e2:
                messagebox.showerror("Error", f"Failed to assign material '{new_material}' to {volume_name}:\n{e2}")
                return

        if hasattr(self.registry, "materialUsageCount"):
            self.registry.materialUsageCount.clear()
            for logical_volume in getattr(self.registry, "logicalVolumeDict", {}).values():
                if getattr(logical_volume, "type", None) == "logical":
                    material = getattr(logical_volume, "material", None)
                    material_name = material.name if hasattr(material, "name") else str(material)
                    self.registry.materialUsageCount[material_name] += 1
        self.modified = True
        self.status_var.set(f"✓ Changed {volume_name}: {old_material} → {new_material}")
        self._update_viewer()

        # Refresh the info display
        self.on_volume_select(None)

    def rename_selected_volume(self):
        """Rename the selected logical volume."""
        if not self.registry:
            return

        selection = self.volume_tree.selection()
        if not selection:
            messagebox.showwarning("No Selection", "Please select a volume to rename")
            return

        lv = self.selected_logical_volume()
        if lv is None:
            messagebox.showerror("Error", "Selected volume not found")
            return
        old_name = lv.name
        new_name = (self.volume_name_var.get() or "").strip()
        if not new_name:
            messagebox.showerror("Error", "New volume name cannot be empty")
            self.volume_name_var.set(old_name)
            return

        if new_name == old_name:
            return

        world_name = getattr(self.registry.getWorldVolume(), 'name', None) if hasattr(self.registry, 'getWorldVolume') else None
        if old_name == world_name:
            messagebox.showerror("Error", "Renaming the world volume is not supported")
            self.volume_name_var.set(old_name)
            return

        if new_name in self.registry.logicalVolumeDict:
            messagebox.showerror("Error", f"A volume named '{new_name}' already exists")
            self.volume_name_var.set(old_name)
            return

        lv = self.registry.logicalVolumeDict.get(old_name)
        if not lv:
            messagebox.showerror("Error", f"Volume '{old_name}' not found")
            return

        # Update registry dict key and LV name
        del self.registry.logicalVolumeDict[old_name]
        lv.name = new_name
        self.registry.logicalVolumeDict[new_name] = lv

        self.modified = True
        self.status_var.set(f"✓ Renamed volume: {old_name} → {new_name}")

        # Refresh UI + select the renamed item
        selected_key = self.volume_rows.get(selection[0])
        if selected_key and selected_key[0] == "logical":
            selected_key = ("logical", new_name, None)
        self.refresh_volume_tree(select=selected_key)
        self._update_viewer()

    def choose_volume_colour(self):
        selection = self.volume_tree.selection()
        if not selection or not self.registry:
            messagebox.showwarning("No Selection", "Please select a volume first")
            return
        volume = self.selected_logical_volume()
        if volume is None or not hasattr(volume, "material"):
            messagebox.showerror("Unsupported Volume", "Select a logical volume to change its color.")
            return

        options = volume.visOptions
        initial = self.volume_colour_var.get()
        if not initial.startswith("#"):
            initial = "#ffffff" if volume is self.world_lv else "#808080"
        _, colour = colorchooser.askcolor(color=initial, parent=self.root, title="Choose Volume Color")
        if colour is None:
            return
        try:
            auxiliary = volume.auxiliary
            if auxiliary is None:
                auxiliary = []
            elif not isinstance(auxiliary, (list, tuple)):
                auxiliary = [auxiliary]
            auxiliary = [aux for aux in auxiliary if aux.auxtype != "bds_vrgba"]
            alpha = options.alpha if options is not None else 0.5
            volume.setColour(colour, alpha=alpha)
            volume.visOptions.randomColour = False
            volume.auxiliary = auxiliary
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to change volume color:\n{exc}")
            return
        self.modified = True
        self.status_var.set(f"Updated color for {volume.name}")
        self.on_volume_select(None)
        self._update_viewer()

    def edit_selected_solid(self):
        selection = self.volume_tree.selection()
        if not selection or not self.registry:
            messagebox.showwarning("No Selection", "Please select a volume first")
            return
        volume = self.selected_logical_volume()
        solid = getattr(volume, "solid", None)
        if solid is None or type(solid).__name__ not in SOLID_PARAMETERS:
            messagebox.showerror("Unsupported Solid", "This solid type cannot be edited.")
            return
        dialog = EditSolidDialog(self.root, self.registry, volume)
        self.root.wait_window(dialog.dialog)
        if dialog.result:
            self.modified = True
            self.status_var.set(f"Updated solid parameters for {volume.name}")
            self.on_volume_select(None)
            self._update_viewer()

    def _format_solid_parameters(self, solid):
        """Return a human-friendly description of common solid parameters."""
        if solid is None:
            return ""

        solid_type = type(solid).__name__
        lunit = getattr(solid, 'lunit', None)
        aunit = getattr(solid, 'aunit', None)

        def fmt(name):
            val = getattr(solid, name, None)
            if val is None:
                return None
            return f"  {name}: {val}"

        lines = []
        if solid_type in SOLID_PARAMETERS:
            for k, _ in SOLID_PARAMETERS[solid_type]:
                v = fmt(k)
                if v:
                    lines.append(v)
        elif solid_type == 'TessellatedSolid':
            # Best-effort: not all versions expose facets count.
            for k in ('nFacets', 'numFacets', 'facets'):
                if hasattr(solid, k):
                    try:
                        val = getattr(solid, k)
                        if isinstance(val, int):
                            lines.append(f"  {k}: {val}")
                        elif hasattr(val, '__len__'):
                            lines.append(f"  {k}: {len(val)}")
                    except Exception:
                        pass
                    break

        if not lines:
            return ""

        if lunit:
            lines.append(f"  lunit: {lunit}")
        if aunit:
            lines.append(f"  aunit: {aunit}")
        return "\n".join(lines) + "\n"
        
    def selected_logical_volume(self):
        selection = self.volume_tree.selection()
        if not selection or not self.registry:
            return None
        key = self.volume_rows.get(selection[0])
        if key is None:
            return None
        kind, name, _ = key
        if kind == "world":
            return self.world_lv
        if kind == "logical":
            return self.registry.logicalVolumeDict.get(name)
        pv = self.registry.physicalVolumeDict.get(name)
        return pv.logicalVolume if pv is not None else None

    def clear_logical_properties(self):
        self.volume_name_var.set("")
        self.volume_type_label.config(text="")
        self.volume_material_var.set("")
        self.volume_colour_var.set("")
        for button in (self.rename_button, self.apply_material_button,
                       self.choose_colour_button, self.edit_solid_button):
            button.config(state=tk.DISABLED)
        self.info_text.config(state=tk.NORMAL)
        self.info_text.delete("1.0", tk.END)
        self.info_text.config(state=tk.DISABLED)
        self.physical_notice.set("Select a placement.")

    def on_volume_select(self, event):
        """Handle volume selection."""
        selection = self.volume_tree.selection()
        if not selection:
            return
        key = self.volume_rows.get(selection[0])
        lv = self.selected_logical_volume()
        
        if key is None or not lv:
            return
        if event is not None and self.physical_creating and key == self._displayed_selection:
            return
        self._displayed_selection = key
        kind, name, index = key
        pv = self.registry.physicalVolumeDict.get(name) if kind == "pv" else None
        self.show_physical_properties(pv, index)
        volume_name = lv.name

        solid = getattr(lv, 'solid', None)
        self.edit_solid_button.config(
            state=tk.NORMAL if solid is not None and type(solid).__name__ in SOLID_PARAMETERS else tk.DISABLED
        )
        
        # Update property display
        self.volume_name_var.set(volume_name)
        
        # Determine type
        if hasattr(lv, 'material'):
            self.volume_type_label.config(text="Logical Volume")
            options = lv.visOptions
            if options is None:
                self.volume_colour_var.set("Default")
            else:
                self.volume_colour_var.set("#{:02x}{:02x}{:02x}".format(
                    *(round(component * 255) for component in options.colour)
                ))
            self.choose_colour_button.config(state=tk.NORMAL)
            mat_name = lv.material.name if hasattr(lv.material, 'name') else str(lv.material)
            self._update_volume_material_dropdown()
            self.volume_material_var.set(mat_name)
            # Disallow world renaming (keeps registry/world stable)
            world_name = getattr(self.registry.getWorldVolume(), 'name', None) if hasattr(self.registry, 'getWorldVolume') else None
            self.rename_button.config(state=tk.DISABLED if volume_name == world_name else tk.NORMAL)
            self.apply_material_button.config(state=tk.NORMAL)
        else:
            self.volume_type_label.config(text="Assembly Volume")
            self.volume_colour_var.set("Not applicable")
            self.choose_colour_button.config(state=tk.DISABLED)
            self._update_volume_material_dropdown()
            self.volume_material_var.set("")
            world_name = getattr(self.registry.getWorldVolume(), 'name', None) if hasattr(self.registry, 'getWorldVolume') else None
            self.rename_button.config(state=tk.DISABLED if volume_name == world_name else tk.NORMAL)
            self.apply_material_button.config(state=tk.DISABLED)
        
        # Show the solid and its parameters
        self.info_text.config(state=tk.NORMAL)
        self.info_text.delete(1.0, tk.END)

        info = ""
        solid = getattr(lv, 'solid', None)
        if solid is not None:
            info = f"Solid Type: {type(solid).__name__}\n"
            if hasattr(solid, 'name'):
                info += f"Solid Name: {solid.name}\n"
            params_text = self._format_solid_parameters(solid)
            if params_text:
                info += "\n" + params_text
        else:
            info = "Assembly volume: no solid.\n"

        self.info_text.insert(1.0, info)
        self.info_text.config(state=tk.DISABLED)
        
    def save_gdml(self):
        """Save GDML to current file."""
        if not self.gdml_file:
            self.save_as_gdml()
            return
        
        self.save_to_file(self.gdml_file)
    
    def save_as_gdml(self):
        """Save GDML to a new file."""
        filename = filedialog.asksaveasfilename(
            title="Save GDML File As",
            defaultextension=".gdml",
            filetypes=[("GDML Files", "*.gdml"), ("All Files", "*.*")]
        )
        
        if not filename:
            return
        
        if self.save_to_file(filename):
            self.gdml_file = filename
            self.update_model_label()
    
    def _ensure_element_definitions(self):
        """Ensure all elements referenced by materials are properly defined.
        
        This method is disabled because pyg4ometry's Reader and Writer handle
        elements correctly. Manual intervention was corrupting valid GDML files.
        
        The original issue this tried to solve (NIST materials being loaded as 
        Materials instead of Elements) should be handled by pyg4ometry itself.
        If there are specific edge cases, they should be fixed in pyg4ometry,
        not with custom workarounds that break valid files.
        """
        # Simply pass through - let pyg4ometry handle element/material handling
        pass
    
    def save_to_file(self, filename):
        """Save registry to file using pyg4ometry Writer."""
        try:
            import pyg4ometry.gdml as gdml
            
            self.status_var.set(f"Saving to {filename}...")
            self.root.update()
            
            # Ensure all element definitions are present before writing
            self._ensure_element_definitions()
            
            # Use pyg4ometry's GDML writer
            writer = gdml.Writer()
            writer.addDetector(self.registry)
            writer.write(filename)
            
            self.modified = False
            self.status_var.set(f"Saved: {Path(filename).name}")
            messagebox.showinfo("Success", f"Successfully saved to {Path(filename).name}")
            return True
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save file:\n{str(e)}")
            self.status_var.set("Error saving file")
            return False
    
    def insert_volume(self):
        """Insert a new volume with CSG shape."""
        if not self.registry:
            return
        
        dialog = InsertVolumeDialog(self.root, self.registry, self.world_lv)

        # Wait until the dialog is closed (Insert or Cancel). Without this, `dialog.result`
        # is checked before the user clicks Insert, so the tree/viewer won't refresh.
        try:
            self.root.wait_window(dialog.dialog)
        except Exception:
            pass

        if dialog.result:
            self.search_var.set("")
            self.refresh_volume_tree(select=("pv", dialog.result["placement"], None))

            self.volume_tree.update_idletasks()
            self.modified = True
            self.status_var.set(f"✓ Inserted volume: {dialog.result['name']}")
            self._update_viewer()

    def insert_gdml(self):
        """Insert volumes from another GDML file."""
        if not self.registry: return
        
        # Check if sys.modules contains cached VtkViewer which might cause issues
        # (similar to the hack at start of file, but good to be safe)
        
        dialog = InsertGDMLDialog(self.root, self.registry, self.world_lv)
        try:
            self.root.wait_window(dialog.dialog)
        except Exception:
            pass
        
        if dialog.result:
            self.search_var.set("")
            self.refresh_volume_tree(select=("pv", dialog.result["placement"], None))
            iname = dialog.result.get('name')
                
            self.volume_tree.update_idletasks()
            self.modified = True
            self.status_var.set(f"✓ Inserted GDML volume: {iname}")
            self._update_viewer()
    
    def delete_volume(self):
        """Delete selected volume."""
        if not self.registry:
            return
        
        selected = self.volume_tree.selection()
        if not selected:
            messagebox.showwarning("No Selection", "Please select a volume to delete.")
            return

        lv = self.selected_logical_volume()
        if lv is None:
            messagebox.showerror("Error", "Selected volume not found")
            return
        volume_name = lv.name
        
        # Confirm deletion
        if not messagebox.askyesno("Confirm Delete", 
                                   f"Are you sure you want to delete volume '{volume_name}'?\n\n"
                                   "This will remove the logical volume and all its physical volume placements."):
            return
        
        # Prevent deletion of world volume
        if volume_name == self.world_lv.name:
            messagebox.showerror("Cannot Delete", "Cannot delete the world volume.")
            return
        
        try:
            # Find and remove all physical volumes using this logical volume
            pv_to_remove = []
            for lv_name, lv in self.registry.logicalVolumeDict.items():
                for pv in lv.daughterVolumes:
                    if pv.logicalVolume.name == volume_name:
                        pv_to_remove.append((lv, pv))
            
            # Remove physical volumes from parent's daughter list and from registry
            for parent_lv, pv in pv_to_remove:
                parent_lv.daughterVolumes.remove(pv)
                # Remove from physicalVolumeDict if it exists
                if hasattr(pv, 'name') and pv.name in self.registry.physicalVolumeDict:
                    del self.registry.physicalVolumeDict[pv.name]
            
            # Remove from registry
            if volume_name in self.registry.logicalVolumeDict:
                lv = self.registry.logicalVolumeDict[volume_name]
                
                # Remove all physical volumes that use this logical volume
                pv_names_to_remove = []
                for pv_name, pv in self.registry.physicalVolumeDict.items():
                    if pv.logicalVolume.name == volume_name:
                        pv_names_to_remove.append(pv_name)
                for pv_name in pv_names_to_remove:
                    del self.registry.physicalVolumeDict[pv_name]
                
                # Remove solid if it exists
                if hasattr(lv, 'solid') and lv.solid.name in self.registry.solidDict:
                    del self.registry.solidDict[lv.solid.name]
                
                # Remove logical volume
                del self.registry.logicalVolumeDict[volume_name]
            
            self.refresh_volume_tree(select=("world", None, None))

            self.modified = True
            self.status_var.set(f"✓ Deleted volume: {volume_name}")
            messagebox.showinfo("Success", f"Volume '{volume_name}' has been deleted.")
            self._update_viewer()
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete volume:\n{str(e)}")
    
    def check_overlaps(self):
        """Check geometry for overlaps using pyg4ometry's mesh-based overlap detection."""
        if not self.registry:
            messagebox.showerror("Error", "No geometry loaded")
            return
        
        # Create progress dialog
        progress_window = tk.Toplevel(self.root)
        progress_window.title("Checking Overlaps")
        progress_window.geometry("600x400")
        progress_window.transient(self.root)
        progress_window.grab_set()
        
        ttk.Label(progress_window, text="Running overlap check...", 
                 font=('TkDefaultFont', 10, 'bold')).pack(pady=10)
        
        # Text widget for results
        result_frame = ttk.Frame(progress_window)
        result_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        result_text = tk.Text(result_frame, wrap=tk.WORD, height=15, font=('Courier', 9))
        result_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        result_scroll = ttk.Scrollbar(result_frame, command=result_text.yview)
        result_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        result_text.config(yscrollcommand=result_scroll.set)
        
        # Close button
        ttk.Button(progress_window, text="Close", command=progress_window.destroy).pack(pady=10)
        
        result_text.insert(tk.END, "Initializing overlap check...\n")
        result_text.insert(tk.END, "="*60 + "\n\n")
        result_text.update()
        
        try:
            import pyg4ometry
            
            # Get world volume
            world_lv = self.registry.worldVolume
            if not world_lv:
                result_text.insert(tk.END, "Error: No world volume found\n")
                return
            
            # Check if geometry contains tessellated solids
            has_tessellated = False
            total_volumes = 0
            
            def check_for_tessellated(lv):
                nonlocal has_tessellated, total_volumes
                total_volumes += 1
                solid = getattr(lv, 'solid', None)  # assembly volumes have no solid
                if getattr(solid, 'type', None) == 'TessellatedSolid':
                    has_tessellated = True
                    return
                for pv in lv.daughterVolumes:
                    if hasattr(pv, 'logicalVolume'):
                        check_for_tessellated(pv.logicalVolume)
            
            check_for_tessellated(world_lv)
            
            result_text.insert(tk.END, f"World volume: {world_lv.name}\n")
            result_text.insert(tk.END, f"Total volumes: {total_volumes}\n")
            result_text.insert(tk.END, f"Daughter volumes: {len(world_lv.daughterVolumes)}\n\n")
            
            if has_tessellated:
                result_text.insert(tk.END, "⚠ WARNING: Tessellated Solids Detected\n")
                result_text.insert(tk.END, "="*60 + "\n\n")
                result_text.insert(tk.END, "This geometry contains tessellated solids (STL meshes).\n\n")
                result_text.insert(tk.END, "pyg4ometry's mesh-based overlap checking can crash\n")
                result_text.insert(tk.END, "on complex tessellated geometries due to CGAL library\n")
                result_text.insert(tk.END, "limitations with high polygon counts.\n\n")
                result_text.insert(tk.END, "Recommended alternatives:\n\n")
                result_text.insert(tk.END, "1. Visual inspection:\n")
                result_text.insert(tk.END, "   Use the VTK viewer to visually inspect overlaps\n\n")
                result_text.insert(tk.END, "2. Export and check in Geant4:\n")
                result_text.insert(tk.END, "   a) Save the GDML file\n")
                result_text.insert(tk.END, "   b) Create a Geant4 macro with:\n")
                result_text.insert(tk.END, "      /geometry/test/run\n\n")
                result_text.insert(tk.END, "3. Simplify STL meshes:\n")
                result_text.insert(tk.END, "   Reduce polygon count before conversion\n\n")
                result_text.update()
                return
            
            result_text.insert(tk.END, f"Checking {len(world_lv.daughterVolumes)} daughter volumes\n\n")
            result_text.insert(tk.END, "This uses mesh-based overlap detection.\n")
            result_text.insert(tk.END, "Checking for:\n")
            result_text.insert(tk.END, "  • Daughter-daughter overlaps\n")
            result_text.insert(tk.END, "  • Coplanar surface overlaps\n")
            result_text.insert(tk.END, "  • Protrusions from mother volume\n\n")
            result_text.update()
            
            # Counter for overlaps
            n_overlaps = [0]
            
            # Redirect logging to capture overlap messages
            import logging
            import io
            log_capture = io.StringIO()
            handler = logging.StreamHandler(log_capture)
            handler.setLevel(logging.ERROR)
            logger = logging.getLogger('pyg4ometry.geant4.LogicalVolume')
            old_level = logger.level
            logger.addHandler(handler)
            logger.setLevel(logging.ERROR)
            
            try:
                result_text.insert(tk.END, "Running overlap checks (this may take a while)...\n")
                result_text.insert(tk.END, "\nNote: Overlap checking on tessellated/STL geometries\n")
                result_text.insert(tk.END, "may be slow or unstable due to mesh complexity.\n\n")
                result_text.update()
                
                try:
                    # Call checkOverlaps on the world logical volume
                    # This will recursively check all daughter volumes
                    world_lv.checkOverlaps(recursive=True, coplanar=True, printOut=False, nOverlapsDetected=n_overlaps)
                    
                    # Get logged overlap messages
                    log_output = log_capture.getvalue()
                    
                    result_text.insert(tk.END, "\n" + "="*60 + "\n")
                    result_text.insert(tk.END, "OVERLAP CHECK RESULTS\n")
                    result_text.insert(tk.END, "="*60 + "\n\n")
                    
                    if n_overlaps[0] > 0:
                        result_text.insert(tk.END, f"⚠ FOUND {n_overlaps[0]} OVERLAP(S)\n\n")
                        if log_output:
                            result_text.insert(tk.END, "Details:\n")
                            result_text.insert(tk.END, "-" * 60 + "\n")
                            result_text.insert(tk.END, log_output)
                        result_text.insert(tk.END, "\n" + "-" * 60 + "\n")
                        result_text.insert(tk.END, "\nYou can visualize the overlaps by viewing the geometry.\n")
                        result_text.insert(tk.END, "Overlaps will be highlighted in the VTK viewer.\n")
                    else:
                        result_text.insert(tk.END, "✓ No overlaps detected\n\n")
                        result_text.insert(tk.END, "Geometry appears to be valid!\n")
                        
                except (MemoryError, SystemError, OSError) as mesh_error:
                    result_text.insert(tk.END, "\n" + "="*60 + "\n")
                    result_text.insert(tk.END, "⚠ OVERLAP CHECK FAILED\n")
                    result_text.insert(tk.END, "="*60 + "\n\n")
                    result_text.insert(tk.END, f"Error: {str(mesh_error)}\n\n")
                    result_text.insert(tk.END, "The mesh-based overlap checking failed, possibly due to:\n")
                    result_text.insert(tk.END, "  • Very complex tessellated/STL geometries\n")
                    result_text.insert(tk.END, "  • High polygon count meshes\n")
                    result_text.insert(tk.END, "  • Memory constraints\n\n")
                    result_text.insert(tk.END, "Consider:\n")
                    result_text.insert(tk.END, "  • Simplifying STL meshes before conversion\n")
                    result_text.insert(tk.END, "  • Checking overlaps in Geant4 directly\n")
                    result_text.insert(tk.END, "  • Using VTK viewer for visual inspection\n")
                
            finally:
                logger.removeHandler(handler)
                logger.setLevel(old_level)
            
            result_text.see(tk.END)
            
        except Exception as e:
            result_text.insert(tk.END, f"\nError during overlap check:\n{str(e)}\n\n")
            import traceback
            result_text.insert(tk.END, traceback.format_exc())
    
    def view_in_vtk(self, embed=None):
        """Launch the VTK viewer with auto-refresh, in the VTK Viewer tab or a separate window."""
        if not self.registry:
            return
        embed = self.can_embed_viewer() if embed is None else embed and self.can_embed_viewer()
        if self.viewer_running() and self.viewer_embedded != embed:
            # Switch between the tab and a separate window by restarting the viewer.
            self.viewer_process.terminate()
            self.viewer_process.wait(timeout=5)

        if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
            messagebox.showerror(
                "VTK viewer unavailable",
                "No X display is available for the interactive VTK viewer.\n\n"
                "Run gdml-editor from a graphical desktop session, or connect with X11 "
                "forwarding enabled (for example, ssh -X).",
            )
            self.status_var.set("VTK viewer unavailable: no X display")
            return
        
        try:
            import tempfile
            import subprocess
            import pyg4ometry.gdml as gdml
            
            self.status_var.set("Launching VTK viewer...")
            self.root.update()
            
            # Create or reuse temporary file
            if not self.viewer_temp_file:
                with tempfile.NamedTemporaryFile(mode='w', suffix='.gdml', delete=False) as tmp:
                    self.viewer_temp_file = tmp.name
            
            # Ensure all element definitions are present before writing
            self._ensure_element_definitions()
            
            # Save current geometry
            writer = gdml.Writer()
            writer.addDetector(self.registry)
            writer.write(self.viewer_temp_file)
            
            # Launch viewer as separate process using run_vtkviewer.py
            viewer_script = Path(__file__).parent / "run_vtkviewer.py"
            if viewer_script.exists():
                # Check if viewer is already running
                if self.viewer_process and self.viewer_process.poll() is None:
                    if self.viewer_embedded:
                        self.left_notebook.select(self.viewer_tab)
                    # Viewer already running, just update the file (auto-refresh will handle it)
                    self.status_var.set("VTK viewer updated (auto-refresh active)")
                    print("✓ Geometry updated - viewer will auto-refresh")
                else:
                    # Launch new viewer with auto-refresh enabled
                    Path(self.viewer_temp_file + ".viewcmd").unlink(missing_ok=True)
                    command = [sys.executable, str(viewer_script), self.viewer_temp_file, "--watch"]
                    self.viewer_embedded = embed
                    if self.viewer_embedded:
                        self.left_notebook.select(self.viewer_tab)
                        self.root.update()
                        command += ["--parent-window", str(self.viewer_host.winfo_id()), "--embed-size",
                                    f"{max(self.viewer_host.winfo_width(), 50)}x{max(self.viewer_host.winfo_height(), 50)}"]
                    self.viewer_process = subprocess.Popen(command)
                    self.status_var.set("VTK viewer launched with auto-refresh")
                    print("\n" + "="*60)
                    print("VTK Viewer Controls:")
                    print("  Rotate:   Left mouse button")
                    print("  Zoom:     Right mouse button or scroll wheel")
                    print("  Identify: Right-click a volume")
                    print("  Pan:      Middle mouse button")
                    print("  Clipping: Click and drag the plane widget")
                    print("  Toggle Clipping: Press 'c' key")
                    print("  Toggle origin cross-section highlights: Press 'x' key")
                    print("  Hide placement: Point at it and press 'h'")
                    print("  Restore: Press 'u' to undo or 'v' to show all")
                    print("  Quit:     Press 'q' in the viewer window")
                    print("\n  AUTO-REFRESH: Enabled - viewer updates when you edit geometry")
                    print("="*60 + "\n")
            else:
                messagebox.showerror("Error", "VTK viewer script (gdml_editor/run_vtkviewer.py) not found")
                self.status_var.set("Viewer script not found")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to launch VTK viewer:\n{str(e)}")
            self.status_var.set("Error launching viewer")
    
    def _update_viewer(self):
        """Update viewer if it's running (for auto-refresh)."""
        if not self.viewer_temp_file or not self.registry:
            return
        
        # Check if viewer process is still running
        if self.viewer_process and self.viewer_process.poll() is None:
            try:
                import pyg4ometry.gdml as gdml
                # Ensure element definitions exist before writing
                self._ensure_element_definitions()
                # Save current geometry to the temp file
                writer = gdml.Writer()
                writer.addDetector(self.registry)
                writer.write(self.viewer_temp_file)
                print("✓ Viewer updated - auto-refresh active")
            except Exception as e:
                print(f"Warning: Could not update viewer: {e}")


def main():
    import sys
    root = tk.Tk()
    app = GDMLEditorApp(root)
    
    # Auto-load file if provided as command-line argument
    if len(sys.argv) > 1:
        gdml_file = sys.argv[1]
        if Path(gdml_file).exists():
            root.after(100, lambda: app._load_gdml_file(gdml_file))
        else:
            print(f"Warning: File not found: {gdml_file}")
    
    root.mainloop()


if __name__ == "__main__":
    main()
