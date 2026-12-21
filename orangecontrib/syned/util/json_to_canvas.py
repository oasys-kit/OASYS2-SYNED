"""
Populate an OASYS canvas from a SYNED json file.

Generic: nothing here depends on a specific widget.

* Widget discovery: every OASYS add-on (entry point "oasys2.addons") may define, in its package
  ``__init__.py``, a list ``config_from_json`` of widget packages. Every widget class in the modules
  of those packages that defines ``syned_classes()`` represents the SYNED objects of those classes:
  magnetic structures (light source widgets) or optical elements (beamline element widgets).
* Widgets fill themselves with ``widget.populate_from_syned(obj) -> list of notes``, where obj is a
  LightSource or a BeamlineElement (see the base widgets in orangecontrib.syned.widgets.gui).
* After populating, the widget rebuilds the SYNED object (``get_light_source()`` or
  ``get_beamline_element()``) and it is compared with the one read from the file: the differences
  are reported, as are the values that the widget's ``check_data()`` would refuse.
* ``build_canvas(beamline, create_node, widget_for_node, add_link)`` creates the nodes and links
  with callables supplied by the caller (the OASYS menu, or a test).
"""
import importlib
import inspect
import pkgutil
import warnings

import numpy

try:    from importlib.metadata import entry_points
except ImportError: from importlib_metadata import entry_points

from syned.beamline.beamline import Beamline
from syned.beamline.beamline_element import BeamlineElement
from syned.storage_ring.light_source import LightSource
from syned.storage_ring.magnetic_structure import MagneticStructure

SYNED_CHANNEL = "Syned Data"
ADDONS_ENTRY_POINT = "oasys2.addons"

# --------------------------------------------------------------------------------------
# widget discovery
# --------------------------------------------------------------------------------------

class WidgetMapping:
    """A widget class and the SYNED class it represents."""
    def __init__(self, syned_class, widget_class):
        self.syned_class  = syned_class
        self.widget_class = widget_class
        self.widget_name  = widget_class.__module__ + "." + widget_class.__name__  # as in the OASYS widget registry
        # light source widgets declare magnetic structures (SYNED widgets) or light source classes (e.g. wofry)
        self.light_source = issubclass(syned_class, (MagneticStructure, LightSource))
        # channel used to link the widget to the previous one (both must use the same)
        self.link_channel = getattr(widget_class, "json_link_channel", SYNED_CHANNEL)

    def accepts(self, obj):
        """widget_class.accepts_syned(obj) if defined (to choose between widgets of the same class), else True."""
        accepts_syned = getattr(self.widget_class, "accepts_syned", None)
        return True if accepts_syned is None else bool(accepts_syned(obj))

    def __repr__(self):
        return "WidgetMapping(%s -> %s)" % (self.syned_class.__name__, self.widget_name)

class WidgetMappings:
    """
    The result of the discovery: mappings, and problems found (modules that cannot be imported,
    widgets without syned_classes()).
    """
    def __init__(self, mappings=None, problems=None):
        self.mappings = mappings or []
        self.problems = problems or []

    def find(self, obj, light_source=False):
        """
        Most specific mapping for obj (closest class in its MRO), or None. Several widgets can declare
        the same class (e.g. a 1D and a 2D widget): the last one whose accepts_syned(obj) is True is used.
        """
        for cls in type(obj).__mro__:
            for mapping in reversed(self.mappings):
                if mapping.syned_class is cls and mapping.light_source == light_source and mapping.accepts(obj):
                    return mapping
        return None

def configured_packages():
    """The widget packages listed in config_from_json by the installed OASYS add-ons."""
    packages = []
    for entry_point in entry_points(group=ADDONS_ENTRY_POINT):
        try:
            addon = importlib.import_module(entry_point.value)
        except Exception:
            continue
        packages += list(getattr(addon, "config_from_json", []) or [])
    return packages

def discover_widget_mappings(packages=None):
    """
    Import the modules of the widget packages (default: configured_packages()) and collect the
    widget classes defining syned_classes(). A later package wins for the same SYNED class.
    """
    if packages is None: packages = configured_packages()
    result = WidgetMappings()
    for package_name in packages:
        try:
            package = importlib.import_module(package_name)
        except Exception as e:
            result.problems.append("Widget package %s cannot be imported: %s" % (package_name, e))
            continue
        for _, module_name, is_package in pkgutil.iter_modules(package.__path__, package_name + "."):
            if is_package: continue
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    module = importlib.import_module(module_name)
            except Exception as e:
                result.problems.append("Widget module %s cannot be imported: %s" % (module_name, e))
                continue
            for _, widget_class in inspect.getmembers(module, inspect.isclass):
                if widget_class.__module__ != module_name: continue  # imported, not defined here
                if not hasattr(widget_class, "populate_from_syned"): continue
                try:
                    syned_classes = widget_class.syned_classes()
                except NotImplementedError as e:
                    result.problems.append("Widget %s cannot load SYNED json: %s" % (widget_class.__name__, e))
                    continue
                except Exception as e:
                    result.problems.append("Widget %s: syned_classes() failed: %s" % (widget_class.__name__, e))
                    continue
                for syned_class in syned_classes:  # a later widget wins for the same class (see find)
                    result.mappings.append(WidgetMapping(syned_class, widget_class))
    return result

# --------------------------------------------------------------------------------------
# comparison
# --------------------------------------------------------------------------------------

_IGNORED_KEYS = ("CLASS_MODULE", "SYNED_JSON_VERSION")

def _empty(value):
    """None and an empty generic BoundaryShape mean the same: no boundary."""
    return value is None or (isinstance(value, dict) and value.get("CLASS_NAME") == "BoundaryShape" and
                             not [k for k in value if k not in ("CLASS_NAME",) + _IGNORED_KEYS])

def _short(value):
    if isinstance(value, dict) and "CLASS_NAME" in value: return value["CLASS_NAME"]
    text = repr(value)
    return text if len(text) < 40 else text[:37] + "..."

def compare_dictionaries(in_file, in_widget, path="", rtol=1e-9, atol=1e-15):
    """
    Differences between two to_dictionary() outputs: list of (path, value in file, value in widget).
    Floats are compared with a tolerance; a different class is one difference (not detailed).
    """
    if _empty(in_file) and _empty(in_widget): return []
    if isinstance(in_file, dict) and isinstance(in_widget, dict):
        if in_file.get("CLASS_NAME") != in_widget.get("CLASS_NAME"):
            return [(path or "class", in_file, in_widget)]  # shown as class names by _short()
        differences = []
        for key in in_file:
            if key in _IGNORED_KEYS or key == "CLASS_NAME": continue
            differences += compare_dictionaries(in_file[key], in_widget.get(key),
                                                (path + "." if path else "") + key, rtol, atol)
        return differences
    if isinstance(in_file, (list, tuple)) and isinstance(in_widget, (list, tuple)) and len(in_file) == len(in_widget):
        differences = []
        for i, (a, b) in enumerate(zip(in_file, in_widget)):
            differences += compare_dictionaries(a, b, "%s[%d]" % (path, i), rtol, atol)
        return differences
    if isinstance(in_file, (int, float, numpy.number)) and isinstance(in_widget, (int, float, numpy.number)) \
            and not isinstance(in_file, bool) and not isinstance(in_widget, bool):
        return [] if numpy.isclose(in_file, in_widget, rtol=rtol, atol=atol) else [(path, in_file, in_widget)]
    return [] if in_file == in_widget else [(path, in_file, in_widget)]

def _rebuild(widget, obj):
    if isinstance(obj, BeamlineElement): return widget.get_beamline_element()
    return widget.get_light_source()

# --------------------------------------------------------------------------------------
# planning and building
# --------------------------------------------------------------------------------------

class PlanItem:
    def __init__(self, mapping, obj, title, propagation_info=None):
        self.mapping = mapping
        self.obj     = obj     # LightSource or BeamlineElement
        self.title   = title
        self.propagation_info = propagation_info  # e.g. wofry propagation settings of the element

def as_beamline(content):
    """Accept a Beamline, a LightSource or a single BeamlineElement."""
    if isinstance(content, Beamline):         return content
    if isinstance(content, LightSource):      return Beamline(light_source=content)
    if isinstance(content, BeamlineElement):  return Beamline(beamline_elements_list=[content])
    raise ValueError("The json file must contain a SYNED Beamline, LightSource or BeamlineElement (found %s)" %
                     type(content).__name__)

def plan_beamline(beamline, mappings):
    """
    Returns (items, unsupported): the widgets to create in beam order, and a list of messages for
    the objects without widget (they are skipped: the next widget is linked to the last one created).
    """
    items, unsupported = [], []

    light_source = beamline.get_light_source()
    if light_source is not None and type(light_source).__name__ != "EmptyLightSource":  # EmptyLightSource: no source
        # a widget for the light source class itself (e.g. a wofry source), else for its magnetic structure
        mapping = mappings.find(light_source, light_source=True)
        magnetic_structure = light_source.get_magnetic_structure()
        if mapping is None and magnetic_structure is not None and type(magnetic_structure) is not MagneticStructure:
            mapping = mappings.find(magnetic_structure, light_source=True)
            if mapping is None:
                unsupported.append("Light source '%s' (%s): no widget." % (light_source.get_name(), type(magnetic_structure).__name__))
        if mapping is not None:
            items.append(PlanItem(mapping, light_source, light_source.get_name() or "Light Source"))

    propagation_info_list = beamline.get_propagation_info_list() if hasattr(beamline, "get_propagation_info_list") else None
    for index, beamline_element in enumerate(beamline.get_beamline_elements()):
        oe = beamline_element.get_optical_element()
        mapping = mappings.find(oe)
        name = oe.get_name() if hasattr(oe, "get_name") else ""
        if mapping is None:
            unsupported.append("Element %d '%s' (%s): no widget." % (index + 1, name, type(oe).__name__))
        else:
            info = propagation_info_list[index] if propagation_info_list and index < len(propagation_info_list) else None
            items.append(PlanItem(mapping, beamline_element, name or type(oe).__name__, propagation_info=info))
    return items, unsupported

def populate_widget(widget, obj, propagation_info=None):
    """
    Populate widget from obj (LightSource or BeamlineElement), switch Automatic Execution on, and
    check the result. Returns the list of notes.

    propagation_info: settings stored with the element in the beamline (e.g. wofry propagator and
    magnification), passed to widget.populate_propagation_from_syned() if the widget defines it.
    """
    try:
        notes = list(widget.populate_from_syned(obj) or [])
        if propagation_info and hasattr(widget, "populate_propagation_from_syned"):
            notes += list(widget.populate_propagation_from_syned(propagation_info) or [])
    except Exception as e:
        return ["could not populate the widget: %s" % e]

    # one "Send Data" on the source then runs the whole chain
    if hasattr(widget, "is_automatic_run"): widget.is_automatic_run = 1

    try:
        widget.check_data()
    except Exception as e:
        notes.append("the widget will refuse to send data: %s" % e)

    try:
        rebuilt = _rebuild(widget, obj)
    except Exception as e:
        notes.append("the widget cannot rebuild the SYNED object: %s" % e)
        return notes
    ignored = set(getattr(widget, "json_ignored_keys", ()))  # keys without meaning for this widget (e.g. V in 1D)
    for path, in_file, in_widget in compare_dictionaries(obj.to_dictionary(), rebuilt.to_dictionary()):
        if path.split(".")[-1] in ignored: continue
        notes.append("%s: %s in file, %s in widget" % (path, _short(in_file), _short(in_widget)))
    return notes

def build_canvas(beamline, create_node, widget_for_node, add_link, mappings=None, x0=100, y0=150, dx=150):
    """
    Create, populate and link the widgets for beamline.

    Parameters
    ----------
    create_node : callable
        ``create_node(widget_name, title, (x, y)) -> node``.
    widget_for_node : callable
        ``widget_for_node(node) -> widget instance``.
    add_link : callable
        ``add_link(source_node, source_channel, sink_node, sink_channel)``.
    mappings : WidgetMappings, optional
        Default: discover_widget_mappings().

    Returns
    -------
    (nodes, report): the created nodes and a list of messages.
    """
    if mappings is None: mappings = discover_widget_mappings()
    items, report = plan_beamline(beamline, mappings)
    report = list(mappings.problems) + report
    nodes = []
    previous = None
    for i, item in enumerate(items):
        node = create_node(item.mapping.widget_name, item.title, (x0 + i * dx, y0))
        nodes.append(node)
        report += ["%s: %s" % (item.title, n) for n in populate_widget(widget_for_node(node), item.obj, item.propagation_info)]
        if previous is not None:
            previous_node, previous_channel = previous
            if previous_channel == item.mapping.link_channel:
                add_link(previous_node, previous_channel, node, item.mapping.link_channel)
            else:
                report.append("%s: not linked to the previous widget (channels %s and %s)" %
                              (item.title, previous_channel, item.mapping.link_channel))
        previous = (node, item.mapping.link_channel)
    return nodes, report
