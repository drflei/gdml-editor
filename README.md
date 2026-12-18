# GDML Editor

A professional GUI application for editing GDML (Geometry Description Markup Language) files with advanced user-defined materials support.

[![Python Version](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![pyg4ometry](https://img.shields.io/badge/pyg4ometry-1.0+-green.svg)](https://github.com/g4edge/pyg4ometry)

## Features

### 🎯 Core Functionality
- **Visual GDML Editing**: Browse and modify GDML geometry files with an intuitive GUI
- **Volume Properties**: Rename logical volumes, change materials and colors, edit primitive solid parameters, and inspect placements
- **Physical volume list**: Select placements and copies to inspect their logical definitions and placement properties together
- **VTK Visualization**: Integrated 3D geometry viewer
- **NIST Database**: Access to 400+ Geant4/NIST materials
- **Save/Load**: Read and write GDML files seamlessly
- **Insert/Delete Volumes**: Create simple shapes and keep the hierarchy up-to-date

### 🔬 User-Defined Materials
- **Compound Materials**: Define materials using molecular formulas (H2O, SiO2, PbF2, etc.)
- **Mixture Materials**: Create materials by element mass fractions
- **Persistent Database**: Materials saved in JSON database for reuse
- **Element Dropdown**: Select from all 118 periodic table elements
- **Type-Ahead Filtering**: Quick element search with autocomplete
- **Advanced Properties**: Optional state, temperature, and pressure settings
- **Material Manager**: Edit, delete, and organize custom materials

### 🚀 Professional Features
- **pyg4ometry Integration**: Leverages native pyg4ometry features
- **Unit Conversions**: Automatic handling of density, temperature, pressure units
- **Error Prevention**: Validation and helpful error messages
- **Search**: Filter the volume tree quickly

## Installation

### From PyPI (Recommended)

```bash
pip install gdml-editor
```

### From Source

```bash
git clone https://github.com/drflei/gdml-editor.git
cd gdml-editor
pip install -e .
```

### Requirements

- Python 3.10+
- pyg4ometry >= 1.0.0
- VTK >= 9.7.2

## Quick Start

### Launch the GUI

```bash
gdml-editor
```

Or from Python:

```python
from gdml_editor.gui import main
main()
```

### Basic Workflow

1. **Start a geometry**: File → New creates an untitled world-only geometry; alternatively, use File → Open GDML...
2. **Select a placement** in the left list, using its copy number, logical volume, and parent to distinguish it.
3. **Edit the logical volume definition** (top right):
    - **Name**: edit and click **Rename**
    - **Material**: choose from the dropdown (existing registry + Geant4/NIST + user-defined) and click **Apply**
    - **Color**: click **Choose...** to set the logical volume's viewer color.
    - **Solid parameters**: click **Edit Solid Parameters...** to edit dimensions and angles of boxes, tubes, cones, spheres, and tori. Values use the solid's existing units and can be GDML expressions. Box and Z lengths are full lengths.
4. **Save**: File → Save or Save As...

The default world is a 1000 × 1000 × 1000 mm box filled with `G4_AIR`. Its dimensions and material can be edited. A new geometry is not written until you save it.

Drag the divider between the geometry structure and the right-hand tabs to resize the panels.

Editing creates a new solid for the selected logical volume, so other volumes and solids sharing the original are unchanged. All placements of the selected logical volume use the new dimensions. Other solid types, including tessellated and Boolean solids, cannot be edited in this dialog.

The bottom-right panel displays the selected placement's name, copy number, position, and rotation. Ordinary placements can be edited; existing units and GDML expressions are retained. The parent and logical volume cannot be changed after insertion. Scale is displayed and preserved. Click **New** to place an existing logical volume in a parent (position in mm, rotation in radians). **Remove** deletes the selected placement and, if it was the last placement, its logical volume; daughter placements and any logical volumes losing their last placement are also removed. Shared logical volumes are retained. Removal is blocked if it would invalidate a border or skin surface. A placement belongs to its parent logical volume, so changes affect every instance of that parent. Generated replica, division, and parameterised copies are individually selectable but their placement properties are read-only. Logical definitions are shared by all their placements. The world and any unplaced logical volumes are also listed so their definitions remain editable.

Colors apply to all placements of the logical volume and are saved as `bds_vrgba` GDML auxiliary metadata. Other GDML viewers may not interpret this visualization metadata.

Use **Edit → Insert Volume...** and select **STL File** or **STEP File** to import CAD geometry. STL coordinates use the selected length unit and are centered by bounding box at the local origin by default; uncheck **Center bounding box at local origin** to retain the file coordinates. The position and rotation then place the solid relative to its parent. STEP dimensions use the units in the file. The selected unit also applies to the placement position, and rotation is entered in degrees. STEP solids are tessellated: by default their assembly hierarchy is retained inside a bounding volume, while **Use flat tessellation** combines the shapes into one solid. The selected material is applied to imported volumes.

To view the geometry in 3D: View → View in VTK

Right-click a volume to display its logical volume and physical placement names. Right-drag still zooms.

In the VTK window, point at a volume and press **H** to hide it, **U** to restore the most recently hidden volume, or **V** to show all hidden volumes. Hiding affects only the selected placement instance, not its daughters or other instances of the same volume. It is temporary, does not change the GDML, and remains in effect while the viewer reloads geometry. With the viewer running, right-click a row in the Geometry Structure panel to hide or show that instance and its daughters, or to show all hidden volumes. On Linux the viewer is embedded in the "VTK Viewer" tab on the right, next to the "Volumes & Placements" tab; View → "View in VTK (separate window)" detaches it.

Press **X** to toggle the colored origin cross-section highlights; **C** separately toggles the clipping plane.

## User-Defined Materials

### Creating a Compound Material

**Example: Lead Fluoride Crystal**

```
1. Materials → Define New Material
2. Name: LeadFluoride
3. Type: Compound (Formula)
4. Density: 7.77 g/cm³
5. Formula: PbF2
6. Click "Save Material"
```

### Creating a Mixture Material

**Example: Stainless Steel 316**

```
1. Materials → Define New Material
2. Name: StainlessSteel316
3. Type: Mixture (Elements)
4. Density: 8.0 g/cm³
5. Add elements:
   - Fe: 0.68
   - Cr: 0.17
   - Ni: 0.12
   - Mo: 0.03
6. Click "Save Material"
```

### Element Selection

The element dropdown provides:
- All 118 periodic table elements
- Type-ahead filtering (type "Fe" to find Iron)
- Common elements quick reference
- Error prevention (no typos)

## Material Database

Materials are stored in `~/.gdml_editor/user_materials.json` and persist across sessions.

**Manage Materials:**
- Materials → Manage User Materials
- View, edit, or delete existing materials
- Export/import by copying JSON file

## Documentation

- [User Materials Guide](docs/USER_MATERIALS_GUIDE.md) - Creating custom materials
- [Element Dropdown Guide](docs/ELEMENT_DROPDOWN_GUIDE.md) - Element selection features

## Examples

### Compound Materials

```python
from gdml_editor import UserMaterialDatabase

db = UserMaterialDatabase()

# Water
db.add_material('Water', {
    'type': 'compound',
    'density': 1.0,
    'density_unit': 'g/cm3',
    'composition': 'H2O',
    'state': 'liquid',
    'temperature': 293.15,
    'temp_unit': 'K'
})

# Silicon Dioxide
db.add_material('SiliconDioxide', {
    'type': 'compound',
    'density': 2.65,
    'density_unit': 'g/cm3',
    'composition': 'SiO2',
    'state': 'solid'
})
```

### Mixture Materials

```python
# Brass
db.add_material('Brass', {
    'type': 'mixture',
    'density': 8.4,
    'density_unit': 'g/cm3',
    'composition': [
        {'element': 'Cu', 'fraction': 0.65},
        {'element': 'Zn', 'fraction': 0.35}
    ],
    'state': 'solid'
})
```

## Architecture

### pyg4ometry-First Design

The application is built on pyg4ometry's native features:
- Uses `MaterialCompound` for chemical formulas
- Uses `Material.add_element_massfraction()` for mixtures
- Leverages NIST element database
- Follows Geant4 unit conventions

### Modular Code Structure

- **Helper Methods**: Unit conversions, element management
- **Single Responsibility**: Each method has one clear purpose
- **Clean Code**: 40% reduction in code complexity
- **Testable**: Isolated functions for easy testing

## Development

### Setup Development Environment

```bash
git clone https://github.com/drflei/gdml-editor.git
cd gdml-editor
pip install -e ".[dev]"
```

### Run Tests

```bash
pytest tests/
```

### Code Quality

```bash
# Format code
black gdml_editor/

# Lint
flake8 gdml_editor/

# Type check
mypy gdml_editor/
```

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## Roadmap

- [ ] Material import/export (CSV, XML)
- [ ] Material templates library
- [ ] Optical properties support
- [ ] Batch material operations
- [ ] Element tooltips with properties
- [ ] Recently used materials
- [ ] Material comparison tools
- [ ] Add/remove CSGs

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Citation

If you use GDML Editor in your research, please cite:

```bibtex
@software{gdml_editor,
  title = {GDML Editor: GUI for GDML Geometry Files},
  author = {GDML Editor Contributors},
  year = {2026},
  url = {https://github.com/drflei/gdml-editor}
}
```

## Acknowledgments

- Built on [pyg4ometry](https://github.com/g4edge/pyg4ometry) by the Geant4 community
- Uses [VTK](https://vtk.org/) for 3D visualization
- Inspired by the needs of space particle physics detector design

## Support

- 📫 Issues: [GitHub Issues](https://github.com/drflei/gdml-editor/issues)
- 📖 Documentation: [Wiki](https://github.com/drflei/gdml-editor/wiki)
- 💬 Discussions: [GitHub Discussions](https://github.com/drflei/gdml-editor/discussions)

## Screenshots

### Main Interface
![Main Interface](docs/screenshots/main_interface.png)

### Material Definition
![Material Definition](docs/screenshots/material_definition.png)

### Element Dropdown
![Element Dropdown](docs/screenshots/element_dropdown.png)

---

**Made with ❤️ for the particle physics community**
