import os

from AnyQt.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from orangecanvas.scheme.link import SchemeLink
from oasys2.canvas.menus import menu as oasys_menu

from syned.util.json_tools import load_from_json_file, load_from_json_url

from orangecontrib.syned.util.json_to_canvas import as_beamline, build_canvas, discover_widget_mappings, WidgetMappings


class SynedMenu(oasys_menu.OMenu):  # referenced through the module: the discovery instantiates every OMenu subclass found here
    def __init__(self):
        super().__init__(name="Syned")
        self.addSubMenu("Load SYNED beamline from JSON file(s)...")
        self.addSubMenu("Load SYNED beamline from JSON URL...")

    def executeAction_1(self, action):
        file_names, _ = QFileDialog.getOpenFileNames(self.canvas_main_window, "Load SYNED beamline(s)", "",
                                                     "JSON files (*.json);;All files (*)")
        if file_names: self._load([(file_name, (lambda f=file_name: load_from_json_file(f))) for file_name in file_names])

    def executeAction_2(self, action):
        url, ok = QInputDialog.getText(self.canvas_main_window, "Load SYNED beamline", "URL of the SYNED json file:")
        url = url.strip()
        if ok and url: self._load([(url, lambda: load_from_json_url(url))])

    TITLE = "Load SYNED beamline"

    def discover_mappings(self):
        """The widgets used for the elements (all add-ons; menus of other add-ons restrict them)."""
        return discover_widget_mappings()

    def convert(self, obj):
        """Hook for menus of other add-ons (e.g. upgrade plain syned to their classes): returns (obj, notes)."""
        return obj, []

    def _load(self, sources):
        """
        sources: list of (name, loader). Each source is loaded in its own row of widgets, in the given
        order; one report at the end. A source that cannot be read is reported, the others are loaded.
        """
        document = self.canvas_main_window.current_document()
        scheme   = document.scheme()
        registry = self.canvas_main_window.widget_registry

        def create_node(widget_name, title, position):
            return document.createNewNode(registry.widget(widget_name), title=title, position=position)

        def add_link(source_node, source_channel, sink_node, sink_channel):
            document.addLink(SchemeLink(source_node=source_node, source_channel=source_channel,
                                        sink_node=sink_node, sink_channel=sink_channel))

        mappings = self.discover_mappings()
        summary, details, attention = [], [], False
        for index, (name, loader) in enumerate(sources):
            label = os.path.basename(name) or name
            try:
                obj, notes = self.convert(loader())
                beamline = as_beamline(obj)
                nodes, report = build_canvas(beamline, create_node, scheme.widget_for_node, add_link,
                                             mappings=mappings if index == 0 else WidgetMappings(mappings.mappings),
                                             y0=self._free_y(scheme))
            except Exception as e:
                summary.append("%s: ERROR, %s" % (label, e))
                details.append("%s: ERROR, %s" % (label, e))
                attention = True
                continue
            summary.append("%s: %d widget(s)" % (label, len(nodes)))
            report = list(notes) + list(report)
            details += ["%s | %s" % (label, line) for line in report]
            attention = attention or bool(report)

        text = "\n".join(summary)
        if attention:
            box = QMessageBox(QMessageBox.Warning, self.TITLE, text + "\n\nSome values need attention.",
                              QMessageBox.Ok, self.canvas_main_window)
            box.setDetailedText("\n".join(details))
            box.exec()
        else:
            QMessageBox.information(self.canvas_main_window, self.TITLE, text)

    @staticmethod
    def _free_y(scheme, y0=150, dy=150):
        """Place the new row below the existing widgets."""
        ys = [node.position[1] for node in scheme.nodes if node.position is not None]
        return y0 if not ys else max(ys) + dy
