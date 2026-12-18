# OASYS-SYNED
Widgets for SYNED (SYNchrotron Elements Dictionary) library

## Loading a SYNED json file into the canvas

Menu **Syned > Load SYNED beamline from JSON file(s)...** (or **...from JSON URL...**) reads one or several
SYNED json files, each containing a Beamline, a LightSource or a BeamlineElement. For each file it creates
one SYNED widget per element, in its own row, filled with the values of the file and linked in beam order.
One report at the end lists, per file, what the widgets cannot represent and what must be set before
sending data; a file that cannot be read is reported and the others are loaded.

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
