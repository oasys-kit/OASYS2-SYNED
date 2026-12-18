# OASYS-SYNED
Widgets for SYNED (SYNchrotron Elements Dictionary) library

## Loading a SYNED json file into the canvas

Menu **Syned > Load SYNED beamline from JSON file...** (or **...from JSON URL...**) reads a SYNED json file
(a Beamline, a LightSource or a BeamlineElement) and creates one SYNED widget per element, filled with the
values of the file and linked in beam order. A report lists what the widgets cannot represent and what must
be set before sending data.

How a widget takes part (no list to update in the loader):

* the add-on lists its widget folders in its package `__init__.py` (found through its existing
  `oasys2.addons` entry point):
  ```python
  config_from_json = ["orangecontrib.syned.widgets.light_sources",
                      "orangecontrib.syned.widgets.beamline_elements"]
  ```
* each widget in those folders declares the SYNED classes it shows:
  ```python
  @classmethod
  def syned_classes(cls): return (Mirror,)
  ```
* optical element widgets fill their own values in `populate_specific_from_syned(optical_element)`
  (return a list of notes, `[]` if nothing specific); name, coordinates, boundary and surface shapes are
  filled by the base widgets (`widgets/gui`). Light source widgets use `populate_magnetic_structure()`.
  In the base widgets, `syned_classes()` and `populate_specific_from_syned()` raise `NotImplementedError`.

After loading, each widget rebuilds its SYNED object and any difference with the file is reported.

Tests: `python -m pytest` (headless, `QT_QPA_PLATFORM=offscreen`).
