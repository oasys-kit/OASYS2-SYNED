"""
json -> widgets: each syned object is copied into its widget (populate_from_syned), then rebuilt by
the widget (get_beamline_element / get_light_source), and must be equal to the original.
"""
import os
import sys
import glob
import textwrap
import importlib

import numpy
import pytest

from syned.beamline.beamline import Beamline
from syned.beamline.beamline_element import BeamlineElement
from syned.beamline.element_coordinates import ElementCoordinates
from syned.beamline.shape import *
from syned.beamline.optical_elements.mirrors.mirror import Mirror
from syned.beamline.optical_elements.crystals.crystal import Crystal, DiffractionGeometry
from syned.beamline.optical_elements.gratings.grating import Grating, GratingVLS, GratingLamellar, GratingBlaze
from syned.beamline.optical_elements.absorbers.filter import Filter
from syned.beamline.optical_elements.absorbers.slit import Slit
from syned.beamline.optical_elements.absorbers.beam_stopper import BeamStopper
from syned.beamline.optical_elements.ideal_elements.screen import Screen
from syned.beamline.optical_elements.ideal_elements.ideal_lens import IdealLens
from syned.beamline.optical_elements.refractors.lens import Lens
from syned.beamline.optical_elements.multilayers.multilayer import Multilayer
from syned.storage_ring.light_source import LightSource
from syned.storage_ring.electron_beam import ElectronBeam
from syned.storage_ring.magnetic_structures.bending_magnet import BendingMagnet
from syned.storage_ring.magnetic_structures.undulator import Undulator
from syned.storage_ring.magnetic_structures.wiggler import Wiggler
from syned.util.json_tools import load_from_json_file, load_from_json_text

from orangecontrib.syned.util.json_to_canvas import (discover_widget_mappings, configured_packages, compare_dictionaries,
                                                     populate_widget, plan_beamline, build_canvas, as_beamline)

from conftest import make_widget, assert_close

RECT  = Rectangle(x_left=-0.01, x_right=0.03, y_bottom=-0.2, y_top=0.1)
ELLI  = Ellipse(a_axis_min=-0.002, a_axis_max=0.004, b_axis_min=-0.05, b_axis_max=0.05)
COORD = ElementCoordinates(p=10.0, q=2.5, angle_radial=numpy.radians(88.0), angle_azimuthal=numpy.radians(90.0))
COORD_NORMAL = ElementCoordinates(p=3.0, q=1.0)

SURFACES = {
    "plane":              Plane(),
    "sphere":             Sphere(radius=12.0, convexity=Convexity.DOWNWARD),
    "spherical_cylinder": SphericalCylinder(radius=5.0, convexity=Convexity.UPWARD, cylinder_direction=Direction.SAGITTAL),
    "ellipsoid":          Ellipsoid(min_axis=0.1, maj_axis=20.0, convexity=Convexity.UPWARD),
    "elliptical_cylinder":EllipticalCylinder(min_axis=0.1, maj_axis=20.0, convexity=Convexity.UPWARD, cylinder_direction=Direction.TANGENTIAL),
    "paraboloid":         Paraboloid(parabola_parameter=0.3, convexity=Convexity.UPWARD),
    "parabolic_cylinder": ParabolicCylinder(parabola_parameter=0.3, convexity=Convexity.DOWNWARD, cylinder_direction=Direction.SAGITTAL),
    "hyperboloid":        Hyperboloid(min_axis=0.2, maj_axis=10.0, convexity=Convexity.UPWARD),
    "hyperbolic_cylinder":HyperbolicCylinder(min_axis=0.2, maj_axis=10.0, convexity=Convexity.UPWARD, cylinder_direction=Direction.TANGENTIAL),
    "toroid":             Toroid(min_radius=0.05, maj_radius=100.0),
}

ELEMENTS = {
    "mirror_coated":   BeamlineElement(Mirror(name="M1", boundary_shape=RECT, surface_shape=Sphere(radius=30.0), coating="Rh", coating_thickness=5e-8), COORD),
    "mirror_uncoated": BeamlineElement(Mirror(name="M2", boundary_shape=ELLI, surface_shape=Plane()), COORD),
    "crystal_thin":    BeamlineElement(Crystal(name="C1", boundary_shape=RECT, surface_shape=Plane(), material="Ge", miller_index_h=2, miller_index_k=2, miller_index_l=0,
                                               diffraction_geometry=DiffractionGeometry.LAUE, asymmetry_angle=numpy.radians(5.0), thickness=1e-4), COORD),
    "crystal_thick":   BeamlineElement(Crystal(name="C2", boundary_shape=RECT, surface_shape=Plane(), material="Si", asymmetry_angle=0.0, thickness=1e5), COORD),
    "grating":         BeamlineElement(Grating(name="G1", boundary_shape=RECT, surface_shape=Plane(), ruling=600e3), COORD),
    "grating_vls":     BeamlineElement(GratingVLS(name="G2", boundary_shape=RECT, surface_shape=Plane(), ruling=800e3, ruling_coeff_linear=1.0, ruling_coeff_quadratic=2.0,
                                                  ruling_coeff_cubic=3.0, ruling_coeff_quartic=4.0, coating="Au", coating_thickness=1e-7), COORD),
    "grating_lamellar":BeamlineElement(GratingLamellar(name="G3", boundary_shape=RECT, surface_shape=Plane(), ruling=1200e3, coating="Pt", coating_thickness=1e-7,
                                                       height=2e-8, ratio_valley_to_period=0.6), COORD),
    "grating_blaze":   BeamlineElement(GratingBlaze(name="G4", boundary_shape=RECT, surface_shape=Plane(), ruling=1200e3, coating="Pt", coating_thickness=1e-7,
                                                    blaze_angle=numpy.radians(1.5), antiblaze_angle=numpy.radians(85.0)), COORD),
    "filter":          BeamlineElement(Filter(name="F1", material="Be", thickness=1e-3), COORD_NORMAL),
    "slit_rect":       BeamlineElement(Slit(name="S1", boundary_shape=RECT), COORD_NORMAL),
    "slit_ellipse":    BeamlineElement(Slit(name="S2", boundary_shape=ELLI), COORD_NORMAL),
    "beam_stopper":    BeamlineElement(BeamStopper(name="BS", boundary_shape=RECT), COORD_NORMAL),
    "screen":          BeamlineElement(Screen(name="Scr"), COORD_NORMAL),
    "ideal_lens":      BeamlineElement(IdealLens(name="L", focal_x=3.0, focal_y=4.0), COORD),
}


def electron_beam(dispersion=False, alpha=0.1):
    eb = ElectronBeam(energy_in_GeV=6.0, energy_spread=0.001, current=0.2, number_of_bunches=400)
    eb.set_twiss_all(1.3e-10, alpha, 6.9, 5e-12, -2 * alpha, 2.6)
    if dispersion: eb.set_dispersion_all(0.01, 0.002, 0.0, 0.0)
    return eb

LIGHT_SOURCES = {
    "bm":            LightSource(name="BM", electron_beam=electron_beam(), magnetic_structure=BendingMagnet(radius=23.5, magnetic_field=0.85, length=0.1)),
    "undulator":     LightSource(name="U18", electron_beam=electron_beam(), magnetic_structure=Undulator(K_vertical=1.5, K_horizontal=0.2, period_length=0.018, number_of_periods=111)),
    "wiggler":       LightSource(name="W", electron_beam=electron_beam(dispersion=True), magnetic_structure=Wiggler(K_vertical=10.0, K_horizontal=0.0, period_length=0.15, number_of_periods=10)),
    "no_correlation":LightSource(name="BM0", electron_beam=electron_beam(alpha=0.0), magnetic_structure=BendingMagnet(radius=23.5, magnetic_field=0.85, length=0.1)),
    "zero_emittance":LightSource(name="Z", electron_beam=ElectronBeam(energy_in_GeV=6.0, energy_spread=0.001, current=0.2),
                                 magnetic_structure=Undulator(K_vertical=1.0, period_length=0.02, number_of_periods=100)),
}


SYNED_PACKAGES = ["orangecontrib.syned.widgets.light_sources", "orangecontrib.syned.widgets.beamline_elements"]
MAPPINGS = discover_widget_mappings(SYNED_PACKAGES)


def populate(obj):
    """Create the widget for obj, populate it; returns (widget, notes including the comparison with obj)."""
    light_source = isinstance(obj, LightSource)
    key = obj.get_magnetic_structure() if light_source else obj.get_optical_element()
    widget = make_widget(MAPPINGS.find(key, light_source=light_source).widget_name)
    return widget, populate_widget(widget, obj)


def rebuild(widget, obj):
    widget.check_data()
    return widget.get_light_source() if isinstance(obj, LightSource) else widget.get_beamline_element()

# ---------------------------------------------------------------------------------------
# round trips: file -> widget -> syned
# ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(ELEMENTS))
def test_element_roundtrip(name):
    original = ELEMENTS[name]
    widget, notes = populate(original)
    assert notes == []
    assert widget.is_automatic_run == 1
    assert_close(original.to_dictionary(), rebuild(widget, original).to_dictionary())


@pytest.mark.parametrize("name", list(SURFACES))
def test_surface_roundtrip(name):
    original = BeamlineElement(Mirror(name="M", boundary_shape=RECT, surface_shape=SURFACES[name], coating="Pt", coating_thickness=1e-8), COORD)
    widget, notes = populate(original)
    assert notes == []
    assert_close(original.to_dictionary(), rebuild(widget, original).to_dictionary())


@pytest.mark.parametrize("name", list(LIGHT_SOURCES))
def test_light_source_roundtrip(name):
    original = LIGHT_SOURCES[name]
    widget, notes = populate(original)
    assert notes == []
    assert_close(original.to_dictionary(), rebuild(widget, original).to_dictionary(), rtol=1e-9, atol=1e-25)
    # 0=2nd moments (x-x' correlation), 1=sizes/divergences, 2=Twiss (dispersion), 3=zero emittance
    expected_type = {"wiggler": 2, "zero_emittance": 3, "no_correlation": 1}.get(name, 0)
    assert widget.type_of_properties == expected_type

# ---------------------------------------------------------------------------------------
# values that the widgets represent differently or cannot represent
# ---------------------------------------------------------------------------------------

def test_circle_boundary_same_geometry():
    original = BeamlineElement(Slit(name="S", boundary_shape=Circle(radius=0.002, x_center=0.001, y_center=-0.003)), COORD_NORMAL)
    widget, notes = populate(original)
    assert notes == ["Circle boundary shown as an Ellipse with equal axes (same geometry).",
                     "optical_element.boundary_shape: Circle in file, Ellipse in widget"]
    boundary = rebuild(widget, original).get_optical_element().get_boundary_shape()
    assert numpy.allclose([boundary._a_axis_min, boundary._a_axis_max, boundary._b_axis_min, boundary._b_axis_max],
                          [-0.001, 0.003, -0.005, -0.001])


def test_grating_vls_without_coating_keeps_vls():
    original = BeamlineElement(GratingVLS(name="G", boundary_shape=RECT, surface_shape=Plane(), ruling=800e3, ruling_coeff_linear=1.0), COORD)
    widget, notes = populate(original)
    assert "coating" in notes[0]
    assert notes[1:] == ["optical_element.coating: None in file, 'Pt' in widget",
                         "optical_element.coating_thickness: None in file, 5e-08 in widget"]
    rebuilt = rebuild(widget, original).get_optical_element()
    assert type(rebuilt) is GratingVLS and rebuilt._ruling_coeff_linear == 1.0


def test_values_not_represented_are_reported():
    _, notes = populate(BeamlineElement(Grating(name="G", surface_shape=Plane(), ruling=600e3), COORD))
    assert notes == ["No boundary shape (unlimited): widget left with its default dimensions; set them before sending.",
                     "optical_element.boundary_shape: None in file, Rectangle in widget"]

    _, notes = populate(BeamlineElement(Mirror(name="M", boundary_shape=MultiplePatch(), surface_shape=Conic()), COORD))
    assert any("MultiplePatch" in n for n in notes) and any("Conic" in n for n in notes)

    _, notes = populate(BeamlineElement(Mirror(name="M", boundary_shape=RECT, surface_shape=Plane()),
                                        ElementCoordinates(p=1, q=1, angle_radial=1.0, angle_radial_out=1.2)))
    assert notes == ["coordinates.angle_radial_out: 1.2 in file, None in widget"]

    _, notes = populate(BeamlineElement(Mirror(name="M", boundary_shape=RECT, surface_shape=Ellipsoid(min_axis=0.1, maj_axis=20.0, p_focus=10.0)), COORD))
    assert notes == ["optical_element.surface_shape.p_focus: 10.0 in file, 0.0 in widget"]

    class MyMirror(Mirror): pass
    _, notes = populate(BeamlineElement(MyMirror(name="X", boundary_shape=RECT, surface_shape=Plane()), COORD))
    assert notes == ["optical_element: MyMirror in file, Mirror in widget"]


@pytest.mark.parametrize("mapping", MAPPINGS.mappings, ids=lambda m: m.widget_class.__name__ + "-" + m.syned_class.__name__)
def test_widget_defaults_are_valid(mapping):
    """A new widget can send data with its default values."""
    widget = make_widget(mapping.widget_name)
    widget.check_data()
    if mapping.light_source: widget.get_light_source()
    else:                    widget.get_beamline_element()


@pytest.mark.parametrize("cls", [Slit, BeamStopper])
@pytest.mark.parametrize("boundary", [Rectangle(0.0, 0.0, 0.0, 0.0), Ellipse(0.0, 0.0, 0.0, 0.0)], ids=["rectangle", "ellipse"])
def test_zero_size_apertures_and_stops_accepted(cls, boundary):
    original = BeamlineElement(cls(name="zero", boundary_shape=boundary), COORD_NORMAL)
    widget, notes = populate(original)
    assert notes == []
    assert_close(original.to_dictionary(), rebuild(widget, original).to_dictionary())


def test_zero_size_refused_for_mirrors():
    widget, notes = populate(BeamlineElement(Mirror(name="M", boundary_shape=Rectangle(0.0, 0.0, 0.0, 0.0), surface_shape=Plane(),
                                                    coating="Pt", coating_thickness=1e-8), COORD))
    assert notes == ["the widget will refuse to send data: Width should be > 0"]


def test_zero_energy_spread_accepted():
    source = LightSource(name="BM", electron_beam=ElectronBeam(energy_in_GeV=6.0, energy_spread=0.0, current=0.2),
                         magnetic_structure=BendingMagnet(radius=23.5, magnetic_field=0.85, length=0.1))
    widget, notes = populate(source)
    assert notes == []


def test_compare_dictionaries():
    a = {"CLASS_NAME": "A", "CLASS_MODULE": "m1", "x": 1.0, "l": [1, 2], "b": None}
    b = {"CLASS_NAME": "A", "CLASS_MODULE": "m2", "x": 1.0 + 1e-12, "l": [1, 3], "b": {"CLASS_NAME": "BoundaryShape"}}
    assert compare_dictionaries(a, b) == [("l[1]", 2, 3)]
    assert compare_dictionaries({"CLASS_NAME": "A"}, {"CLASS_NAME": "B"}) == [("class", {"CLASS_NAME": "A"}, {"CLASS_NAME": "B"})]

# ---------------------------------------------------------------------------------------
# discovery
# ---------------------------------------------------------------------------------------

def test_discovery_of_installed_addons():
    assert set(SYNED_PACKAGES) <= set(configured_packages())  # config_from_json of orangecontrib.syned (any add-on order)
    mappings = discover_widget_mappings(SYNED_PACKAGES)  # other add-ons (e.g. wofry) may add their own widgets
    assert mappings.problems == []
    found = {m.syned_class.__name__: m.widget_class.__name__ for m in mappings.mappings}
    assert found == {"BendingMagnet": "OWBMLightSource", "Undulator": "OWUndulatorLightSource", "Wiggler": "OWWigglerLightSource",
                     "Mirror": "OWMirror", "Crystal": "OWCrystal", "Grating": "OWGrating", "GratingVLS": "OWGrating",
                     "GratingLamellar": "OWGrating", "GratingBlaze": "OWGrating", "Filter": "OWFilter", "Slit": "OWSlit",
                     "BeamStopper": "OWBeamStopper", "Screen": "OWScreen", "IdealLens": "OWIdealLens"}


def test_find_most_specific():
    assert MAPPINGS.find(GratingBlaze()).syned_class is GratingBlaze
    assert MAPPINGS.find(Lens()) is None
    class MyMirror(Mirror): pass
    assert MAPPINGS.find(MyMirror()).syned_class is Mirror
    assert MAPPINGS.find(Undulator(), light_source=True).widget_class.__name__ == "OWUndulatorLightSource"
    assert MAPPINGS.find(Undulator()) is None  # not an optical element


FAKE_WIDGETS = """
from syned.beamline.optical_elements.mirrors.mirror import Mirror
from syned.beamline.optical_elements.multilayers.multilayer import Multilayer
from orangecontrib.syned.widgets.gui.ow_optical_element import OWOpticalElementWithSurfaceShape
from orangecontrib.syned.widgets.beamline_elements.ow_mirror import OWMirror

class OWNoSynedClasses(OWOpticalElementWithSurfaceShape):  # forgot syned_classes()
    name = "No syned classes"

class OWNoSpecific(OWOpticalElementWithSurfaceShape):      # forgot populate_specific_from_syned()
    name = "No specific"
    @classmethod
    def syned_classes(cls): return (Multilayer,)
    def draw_specific_box(self): super().draw_specific_box(self.tab_bas)

class OWForgetful(OWMirror):                               # forgets the coating
    name = "Forgetful"
    def populate_specific_from_syned(self, optical_element): return []
"""

@pytest.fixture
def fake_package(tmp_path, monkeypatch):
    package = tmp_path / "fake_syned_widgets"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "ow_fake.py").write_text(textwrap.dedent(FAKE_WIDGETS))
    (package / "ow_broken.py").write_text("raise ImportError('missing dependency')\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    yield "fake_syned_widgets"
    for name in [m for m in sys.modules if m.startswith("fake_syned_widgets")]: del sys.modules[name]


def test_discovery_problems_and_checks(fake_package):
    mappings = discover_widget_mappings(SYNED_PACKAGES + [fake_package])
    assert sorted(mappings.problems) == [
        "Widget OWNoSynedClasses cannot load SYNED json: syned_classes() must be defined in OWNoSynedClasses",
        "Widget module fake_syned_widgets.ow_broken cannot be imported: missing dependency"]
    assert MAPPINGS.find(Mirror()).widget_class.__name__ == "OWMirror"
    assert mappings.find(Mirror()).widget_class.__name__ == "OWForgetful"  # later package wins

    beamline = Beamline(beamline_elements_list=[ELEMENTS["mirror_coated"],
                                                BeamlineElement(Multilayer(name="ML", boundary_shape=RECT, surface_shape=Plane()), COORD)])
    nodes, report = FakeCanvas().build(beamline, mappings=mappings)
    assert len(nodes) == 2
    assert report[2:] == ["M1: optical_element.coating: 'Rh' in file, 'Pt' in widget",
                          "ML: could not populate the widget: populate_specific_from_syned() must be defined in OWNoSpecific"]

# ---------------------------------------------------------------------------------------
# planning / building with a fake canvas
# ---------------------------------------------------------------------------------------

class FakeCanvas:
    def __init__(self):
        self.nodes, self.links, self.widgets = [], [], {}

    def create_node(self, widget_name, title, position):
        node = (len(self.nodes), widget_name, title, position)
        self.nodes.append(node)
        self.widgets[node] = make_widget(widget_name)
        return node

    def widget_for_node(self, node):
        return self.widgets[node]

    def add_link(self, source, source_channel, sink, sink_channel):
        self.links.append((source[0], source_channel, sink[0], sink_channel))

    def build(self, beamline, mappings=MAPPINGS, **kwargs):
        return build_canvas(beamline, self.create_node, self.widget_for_node, self.add_link, mappings=mappings, **kwargs)


def full_beamline():
    beamline = Beamline(light_source=LIGHT_SOURCES["undulator"])
    for name in ["slit_rect", "mirror_coated", "grating_blaze", "crystal_thin", "filter", "ideal_lens", "screen"]:
        beamline.append_beamline_element(ELEMENTS[name])
    return beamline


def test_build_canvas_full_beamline():
    canvas = FakeCanvas()
    beamline = full_beamline()
    nodes, report = canvas.build(beamline)
    assert report == []
    assert [n[2] for n in nodes] == ["U18", "S1", "M1", "G4", "C1", "F1", "L", "Scr"]
    assert [n[3] for n in nodes] == [(100 + 150 * i, 150) for i in range(8)]
    assert canvas.links == [(i, "Syned Data", i + 1, "Syned Data") for i in range(7)]
    assert all(canvas.widgets[node].is_automatic_run == 1 for node in nodes[1:])

    rebuilt = Beamline(light_source=canvas.widgets[nodes[0]].get_light_source())
    for node in nodes[1:]: rebuilt.append_beamline_element(canvas.widgets[node].get_beamline_element())
    assert_close(beamline.to_dictionary(), rebuilt.to_dictionary(), rtol=1e-9, atol=1e-25)


def test_build_canvas_from_json_text():
    nodes, report = FakeCanvas().build(load_from_json_text(full_beamline().to_json()))
    assert len(nodes) == 8 and report == []


def test_unsupported_elements_are_skipped_and_reported():
    beamline = Beamline(light_source=LIGHT_SOURCES["bm"],
                        beamline_elements_list=[ELEMENTS["slit_rect"], BeamlineElement(Lens(name="lens1"), COORD_NORMAL), ELEMENTS["screen"]])
    canvas = FakeCanvas()
    nodes, report = canvas.build(beamline)
    assert [n[2] for n in nodes] == ["BM", "S1", "Scr"]
    assert canvas.links == [(0, "Syned Data", 1, "Syned Data"), (1, "Syned Data", 2, "Syned Data")]
    assert report == ["Element 2 'lens1' (Lens): no widget."]


def test_widget_check_failures_are_reported():
    source = LightSource(name="BM", electron_beam=ElectronBeam(energy_in_GeV=6.0, energy_spread=0.001, current=0.0),
                         magnetic_structure=BendingMagnet(radius=23.5, magnetic_field=0.85, length=0.1))
    no_surface = BeamlineElement(Mirror(name="M", boundary_shape=RECT), COORD)
    nodes, report = FakeCanvas().build(Beamline(light_source=source, beamline_elements_list=[no_surface]))
    assert len(nodes) == 2
    assert report == ["BM: the widget will refuse to send data: Ring Current should be > 0",
                      "M: No surface shape defined (generic SurfaceShape): widget left as Plane; set it before sending.",
                      "M: optical_element.surface_shape: SurfaceShape in file, Plane in widget"]


def test_as_beamline():
    light_source = LIGHT_SOURCES["bm"]
    assert as_beamline(light_source).get_light_source() is light_source
    assert as_beamline(ELEMENTS["screen"]).get_beamline_elements() == [ELEMENTS["screen"]]
    with pytest.raises(ValueError):
        as_beamline(Mirror())


def test_empty_light_source_gives_no_widget():
    items, unsupported = plan_beamline(Beamline(beamline_elements_list=[ELEMENTS["screen"]]), MAPPINGS)
    assert [i.title for i in items] == ["Scr"] and unsupported == []

# ---------------------------------------------------------------------------------------
# files of the syned test suite
# ---------------------------------------------------------------------------------------

SYNED_DATA = os.path.join(os.path.dirname(__file__), "..", "..", "syned", "tests", "data")

@pytest.mark.skipif(not os.path.isdir(SYNED_DATA), reason="syned repository not found next to OASYS2-SYNED")
@pytest.mark.parametrize("file_name", sorted(glob.glob(os.path.join(SYNED_DATA, "*.json"))), ids=os.path.basename)
def test_syned_data_files(file_name):
    nodes, report = FakeCanvas().build(as_beamline(load_from_json_file(file_name)))
    assert len(nodes) >= 1
    assert not any("could not populate" in r for r in report), report

# ---------------------------------------------------------------------------------------
# menu discovery
# ---------------------------------------------------------------------------------------

def test_menu_discovered():
    from oasys2.canvas.registry import discovery
    menus = list(discovery.omenus_from_package("orangecontrib.syned.menu"))
    assert [type(m).__name__ for m in menus] == ["SynedMenu"]
    assert menus[0].getSubMenuNamesList() == ["Load SYNED beamline from JSON file(s)...", "Load SYNED beamline from JSON URL..."]


# ---------------------------------------------------------------------------------------
# widgets of other add-ons: own link channel, light source classes, propagation settings
# ---------------------------------------------------------------------------------------

OTHER_ADDON = """
from syned.storage_ring.light_source import LightSource
from syned.beamline.beamline import Beamline
from syned.beamline.optical_elements.absorbers.slit import Slit

class PkgSource(LightSource): pass        # an add-on light source, without magnetic structure

class PkgSlit(Slit): pass

class PkgBeamline(Beamline):
    def __init__(self, light_source=None, beamline_elements_list=None, infos=None):
        super().__init__(light_source=light_source, beamline_elements_list=beamline_elements_list)
        self._infos = infos or []
    def get_propagation_info_list(self): return self._infos

class _Fake:
    json_link_channel = "Pkg Data"
    def check_data(self): pass

class OWPkgSource(_Fake):
    @classmethod
    def syned_classes(cls): return (PkgSource,)
    def populate_from_syned(self, light_source): self.obj = light_source; return []
    def get_light_source(self): return self.obj

class OWPkgSource2D(OWPkgSource):          # same class, chosen by accepts_syned()
    @classmethod
    def accepts_syned(cls, light_source): return light_source.get_name().endswith("2D")

class OWPkgSlit(_Fake):
    @classmethod
    def syned_classes(cls): return (PkgSlit,)
    def populate_from_syned(self, beamline_element): self.obj = beamline_element; return []
    def populate_propagation_from_syned(self, info): self.info = info; return ["propagator %s" % info["propagator"]]
    def get_beamline_element(self): return self.obj
"""

@pytest.fixture
def other_addon(tmp_path, monkeypatch):
    package = tmp_path / "fake_addon_widgets"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "ow_pkg.py").write_text(textwrap.dedent(OTHER_ADDON))
    monkeypatch.syspath_prepend(str(tmp_path))
    yield importlib.import_module("fake_addon_widgets.ow_pkg")
    for name in [m for m in sys.modules if m.startswith("fake_addon_widgets")]: del sys.modules[name]


def test_other_addon_channel_source_and_propagation(other_addon):
    mappings = discover_widget_mappings(SYNED_PACKAGES + ["fake_addon_widgets"])
    beamline = other_addon.PkgBeamline(light_source=other_addon.PkgSource(name="src"),
                                       infos=[{"propagator": "Zoom"}, {}])
    beamline.append_beamline_element(BeamlineElement(other_addon.PkgSlit(name="s1", boundary_shape=RECT), COORD))
    beamline.append_beamline_element(BeamlineElement(Screen(name="scr"), COORD))  # a SYNED widget: other channel
    canvas = FakeCanvas()
    nodes, report = canvas.build(beamline, mappings=mappings)

    assert [n[1].rsplit(".", 1)[1] for n in nodes] == ["OWPkgSource", "OWPkgSlit", "OWScreen"]
    assert canvas.links == [(0, "Pkg Data", 1, "Pkg Data")]
    assert canvas.widgets[nodes[1]].info == {"propagator": "Zoom"}
    assert report == ["s1: propagator Zoom", "scr: not linked to the previous widget (channels Pkg Data and Syned Data)"]


def test_accepts_syned_chooses_between_widgets_of_the_same_class(other_addon):
    mappings = discover_widget_mappings(["fake_addon_widgets"])
    assert mappings.find(other_addon.PkgSource(name="src 2D"), light_source=True).widget_class.__name__ == "OWPkgSource2D"
    assert mappings.find(other_addon.PkgSource(name="src"), light_source=True).widget_class.__name__ == "OWPkgSource"
