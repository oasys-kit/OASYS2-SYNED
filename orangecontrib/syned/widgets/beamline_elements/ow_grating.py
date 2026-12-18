
from orangewidget.settings import Setting
from orangewidget import gui

from oasys2.widget import gui as oasysgui
from oasys2.widget.util import congruence
from oasys2.canvas.util.canvas_util import add_widget_parameters_to_module

from orangecontrib.syned.widgets.gui.ow_optical_element import OWOpticalElementWithSurfaceShape
from syned.beamline.optical_elements.gratings.grating import Grating, GratingVLS, GratingBlaze, GratingLamellar

import numpy
from numpy import pi


class OWGrating(OWOpticalElementWithSurfaceShape):

    name = "Grating"
    description = "Syned: Grating"
    icon = "icons/grating.png"
    priority = 8

    ruling_at_center = Setting(800e3)

    coating_flag = Setting(0)
    coating_material = Setting("Pt")
    coating_thickness = Setting(5e-8)

    grating_kind = Setting(0) # 0=Undefined, 1=Lamellar, 2=Blaze
    ruling_type = Setting(0) # 0=constant, 1=VLS
    vls_coeff_1 = Setting(0.0)
    vls_coeff_2 = Setting(0.0)
    vls_coeff_3 = Setting(0.0)
    vls_coeff_4 = Setting(0.0)

    lamellar_height = Setting(1e-6)
    lamellar_ratio = Setting(0.5)
    angle_blaze_deg = Setting(0.2)
    angle_antiblaze_deg = Setting(90.0)

    def __init__(self):
        super().__init__()

    def draw_specific_box(self):

        self.tab_shape = oasysgui.createTabPage(self.tabs_setting, "Surface Shape")
        self.tab_gra = oasysgui.createTabPage(self.tabs_setting, "Grating Setting")

        super().draw_specific_box(self.tab_shape)

        self.ruling_box = oasysgui.widgetBox(self.tab_gra, "Ruling", addSpace=True, orientation="vertical")



        gui.comboBox(self.ruling_box, self, "ruling_type", label="Ruling type", labelWidth=350,
                     items=["Constant", "Variable Line Spacing (VLS)"],
                     callback=self.set_visibility,
                     sendSelectedValue=False, orientation="horizontal")

        oasysgui.lineEdit(self.ruling_box, self, "ruling_at_center", "Ruling at Center [lines/m]", labelWidth=180, valueType=float, orientation="horizontal")


        self.ruling_subbox = oasysgui.widgetBox(self.ruling_box, "", addSpace=False, orientation="horizontal",)
        ruling_subbox_left = oasysgui.widgetBox(self.ruling_subbox, "", addSpace=False, orientation="vertical",)
        ruling_subbox_right = oasysgui.widgetBox(self.ruling_subbox, "", addSpace=False, orientation="vertical",)

        oasysgui.lineEdit(ruling_subbox_left,  self, "vls_coeff_1", "b1 lines/m^2", labelWidth=115, valueType=float, orientation="horizontal")
        oasysgui.lineEdit(ruling_subbox_left,  self, "vls_coeff_2", "b2 lines/m^3", labelWidth=115, valueType=float, orientation="horizontal")
        oasysgui.lineEdit(ruling_subbox_right, self, "vls_coeff_3", "b3 lines/m^4", labelWidth=115, valueType=float, orientation="horizontal")
        oasysgui.lineEdit(ruling_subbox_right, self, "vls_coeff_4", "b4 lines/m^5", labelWidth=115, valueType=float, orientation="horizontal")


        self.coating_box = oasysgui.widgetBox(self.tab_gra, "Coating", addSpace=True, orientation="vertical")

        gui.comboBox(self.coating_box, self, "coating_flag", label="Define coating", labelWidth=350,
                     items=["No", "Yes"],
                     callback=self.set_visibility,
                     sendSelectedValue=False, orientation="horizontal")

        self.coating_subbox = oasysgui.widgetBox(self.coating_box, "", addSpace=True, orientation="vertical")
        oasysgui.lineEdit(self.coating_subbox, self, "coating_material", "Material [Chemical Formula]", labelWidth=260, valueType=str, orientation="horizontal")
        oasysgui.lineEdit(self.coating_subbox, self, "coating_thickness", "Thickness [m]", labelWidth=260, valueType=float, orientation="horizontal")

        self.kind_box = oasysgui.widgetBox(self.tab_gra, "Kind", addSpace=True, orientation="vertical")

        gui.comboBox(self.kind_box, self, "grating_kind", label="Ruling Shape", labelWidth=350,
                     items=["Undefined", "Lamellar", "Blaze"],
                     callback=self.set_visibility,
                     sendSelectedValue=False, orientation="horizontal")

        self.kind_box_lamellar = oasysgui.widgetBox(self.kind_box, "", addSpace=True, orientation="vertical")
        self.kind_box_blaze = oasysgui.widgetBox(self.kind_box, "", addSpace=True, orientation="vertical")

        oasysgui.lineEdit(self.kind_box_lamellar, self, "lamellar_height", "Height [m]", labelWidth=180, valueType=float, orientation="horizontal")
        oasysgui.lineEdit(self.kind_box_lamellar, self, "lamellar_ratio", "Valley/period ratio", labelWidth=180, valueType=float, orientation="horizontal")

        oasysgui.lineEdit(self.kind_box_blaze, self, "angle_blaze_deg", "Blaze angle [deg]", labelWidth=180, valueType=float, orientation="horizontal")
        oasysgui.lineEdit(self.kind_box_blaze, self, "angle_antiblaze_deg", "Antiblaze angle [deg]", labelWidth=180, valueType=float, orientation="horizontal")

        self.set_visibility()

    def set_visibility(self):
        self.kind_box_lamellar.setVisible(self.grating_kind == 1)
        self.kind_box_blaze.setVisible(self.grating_kind == 2)

        self.ruling_subbox.setVisible(self.ruling_type == 1)
        self.coating_subbox.setVisible(self.coating_flag == 1)

    def get_optical_element(self):

        if self.ruling_type == 0:
            b1 = 0.0
            b2 = 0.0
            b3 = 0.0
            b4 = 0.0
        else:
            b1 = self.vls_coeff_1
            b2 = self.vls_coeff_2
            b3 = self.vls_coeff_3
            b4 = self.vls_coeff_4

        if self.coating_flag == 0:
            coating_material = None
            coating_thickness = None
        else:
            coating_material = self.coating_material
            coating_thickness = self.coating_thickness


        if self.grating_kind == 0:  # undefined grating type
            if self.coating_flag == 0:   # for compatibility with previous versions
                return Grating(name=self.oe_name,
                    boundary_shape=self.get_boundary_shape(),
                    surface_shape=self.get_surface_shape(),
                    ruling=self.ruling_at_center)
            else:
                return GratingVLS(name=self.oe_name,
                    boundary_shape=self.get_boundary_shape(),
                    surface_shape=self.get_surface_shape(),
                    ruling=self.ruling_at_center,
                    ruling_coeff_linear=b1,
                    ruling_coeff_quadratic=b2,
                    ruling_coeff_cubic=b3,
                    ruling_coeff_quartic=b4,
                    coating=coating_material,
                    coating_thickness=coating_thickness,
                    )
        elif self.grating_kind == 1:
            return GratingLamellar(name=self.oe_name,
                boundary_shape=self.get_boundary_shape(),
                surface_shape=self.get_surface_shape(),
                ruling=self.ruling_at_center,
                ruling_coeff_linear=b1,
                ruling_coeff_quadratic=b2,
                ruling_coeff_cubic=b3, # GratingLamellar has no quartic coefficient
                coating=coating_material,
                coating_thickness=coating_thickness,
                height=self.lamellar_height,
                ratio_valley_to_period=self.lamellar_ratio)
        elif self.grating_kind == 2:
            return GratingBlaze(name=self.oe_name,
                boundary_shape=self.get_boundary_shape(),
                surface_shape=self.get_surface_shape(),
                ruling=self.ruling_at_center,
                ruling_coeff_linear=b1,
                ruling_coeff_quadratic=b2,
                ruling_coeff_cubic=b3,
                ruling_coeff_quartic=b4,
                coating=coating_material,
                coating_thickness=coating_thickness,
                blaze_angle=self.angle_blaze_deg*pi/180,
                antiblaze_angle=self.angle_antiblaze_deg*pi/180)

    def check_data(self):
        super().check_data()

        congruence.checkStrictlyPositiveNumber(self.ruling_at_center, "Ruling at Center")

    @classmethod
    def syned_classes(cls): return (Grating, GratingVLS, GratingLamellar, GratingBlaze)

    def populate_specific_from_syned(self, optical_element):
        notes = []
        self.ruling_at_center = optical_element._ruling

        coefficients = [getattr(optical_element, "_ruling_coeff_" + n, 0.0) or 0.0 for n in ("linear", "quadratic", "cubic", "quartic")]
        self.ruling_type = 1 if any(c != 0.0 for c in coefficients) else 0
        self.vls_coeff_1, self.vls_coeff_2, self.vls_coeff_3, self.vls_coeff_4 = coefficients

        coating = getattr(optical_element, "_coating", None)
        self.coating_flag = 0 if coating is None else 1
        if coating is not None:
            self.coating_material  = coating
            self.coating_thickness = getattr(optical_element, "_coating_thickness", None) or 0.0

        if isinstance(optical_element, GratingLamellar):
            self.grating_kind = 1
            self.lamellar_height = optical_element._height
            self.lamellar_ratio  = optical_element._ratio_valley_to_period
        elif isinstance(optical_element, GratingBlaze):
            self.grating_kind = 2
            self.angle_blaze_deg     = round(numpy.degrees(optical_element._blaze_angle), 10)
            self.angle_antiblaze_deg = round(numpy.degrees(optical_element._antiblaze_angle), 10)
        else:
            self.grating_kind = 0
            if isinstance(optical_element, GratingVLS) and coating is None:
                # get_optical_element() builds a plain Grating (no VLS) when kind=0 and there is no coating
                self.coating_flag = 1
                notes.append("GratingVLS without coating: the widget needs 'coating' on to keep the VLS coefficients; "
                             "coating set to the widget default (%s)." % self.coating_material)
        self.set_visibility()
        return notes

add_widget_parameters_to_module(__name__)

