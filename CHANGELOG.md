# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.2.0] - 2026-12-17

### Added
- The VTK viewer opens in a "VTK Viewer" tab beside Volumes & Placements on Linux/X11 (other platforms keep the separate window); View → "View in VTK (separate window)" detaches it.
- Right-click a row in Geometry Structure to hide or show it (with its daughters) in a running VTK viewer, or show all hidden volumes.

### Changed
- Renamed the Physical Volumes panel to Geometry Structure; it shows the model file name and lists placements as a mother → daughters hierarchy.
- List a placement once per instance (copies 0, 1, 2, ...) when its parent logical volume occurs several times in the hierarchy.
- Require VTK 9.7.2 or newer (removed the `<9.6` cap).

## [1.1.2] - 2026-12-17

### Added
- Create new world-only geometries and inspect volume and placement names by right-clicking in the viewer.
- Select individual replica, division, and parameterised copies in the placement list.

### Fixed
- Import STL and STEP geometry with correct units, assembly handling, and rollback on failure.
- Remove unreachable logical volumes when their last placements are removed.

## [1.1.1] - 2026-12-08

### Added
- Inspect, edit, insert, and remove physical volume placements in the editor.

## [1.0.9] - 2026-12-08

### Added
- Edit colors and supported primitive solid parameters for logical volumes.
- Hide, restore, and show hidden physical placements in the VTK viewer.
- Toggle colored origin cross-section highlights independently of the clipping plane.

## [1.0.8] - 2026-09-22

### Fixed
- Restored interactive Linux VTK viewing by constraining VTK to versions before 9.6, which retain the X11 render window required by pyg4ometry.
- Preserve the active X11 display instead of overriding `DISPLAY` with a hard-coded value.
- Report a clear error when the interactive viewer is launched without an available Linux X display.

### Planned
- Material import/export (CSV, XML)
- Material templates library
- Optical properties support
- Batch material operations
- Element tooltips with properties
- Recently used materials
- Material comparison tools

## [1.0.7] - 2026-09-22

### Changed
- Renamed the Physical Volumes panel to Geometry Structure; it shows the model file name and lists placements as a mother → daughters hierarchy.
- Removed Windows from the release CI matrix so publishing depends only on Ubuntu validation.

## [1.0.6] - 2026-09-21

### Changed
- Renamed the Physical Volumes panel to Geometry Structure; it shows the model file name and lists placements as a mother → daughters hierarchy.
- Synchronized the package and runtime version metadata at 1.0.6.
- Corrected the documented minimum Python version to 3.10.
- Made the NIST integration test skip cleanly when pyg4ometry's native dependency is unavailable.

## [1.0.5] - 2026-09-21

### Changed
- Renamed the Physical Volumes panel to Geometry Structure; it shows the model file name and lists placements as a mother → daughters hierarchy.
- Removed macOS from the release CI matrix because the hosted runner cannot load pyg4ometry's OpenCascade dependency.
- Release CI now validates Ubuntu and Windows builds.

## [1.0.4] - 2026-09-21

### Added
- Restored the visible Materials menu in the GUI
- Added persistent user-defined compound and mixture materials
- Added create, edit, delete, and material assignment workflows
- Added tests for material persistence and element availability

### Fixed
- Kept package metadata, runtime version, and repository links consistent

## [1.0.1] - 2026-01-11

### Changed
- Renamed the Physical Volumes panel to Geometry Structure; it shows the model file name and lists placements as a mother → daughters hierarchy.
- Removed unused publication helper scripts and `.bak` files; updated docs accordingly
- Updated tests to import `gdml_editor.gui` and added `tests/conftest.py` for reliable imports
- Kept VTK viewer launch using the in-package `gdml_editor/run_vtkviewer.py` (no root fallback)

## [1.0.0] - 2026-01-09

### Added
- Initial release of GDML Editor
- GUI application for editing GDML geometry files
- User-defined materials feature
  - Compound materials using molecular formulas
  - Mixture materials by element mass fractions
  - Persistent JSON database for materials
  - Material management dialog (view, edit, delete)
- Element dropdown selector with 118 periodic table elements
- Type-ahead filtering for element selection
- Common elements quick reference
- NIST material database integration (400+ materials)
- VTK visualization integration
- Material search and filtering
- pyg4ometry-first architecture
- Comprehensive documentation
  - User Materials Guide
  - Element Dropdown Guide
  - Implementation Summary
  - Refactoring Summary
  - Code Comparison

### Features
- Browse logical volumes in tree view
- View volume properties
- Change materials on volumes
- Save/load GDML files
- Unit conversions (density, temperature, pressure)
- Advanced material properties (state, temperature, pressure)
- Error validation and helpful messages

### Technical
- Clean, modular code architecture
- Helper methods for unit conversions
- Single responsibility principle
- 40% code reduction through refactoring
- Dictionary-based conversions (O(1) lookup)
- Element caching in registry
- Type-ahead autocomplete
- Comprehensive test suite
