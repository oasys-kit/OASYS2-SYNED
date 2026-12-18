from AnyQt.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from orangecanvas.scheme.link import SchemeLink
from oasys2.canvas.menus import menu as oasys_menu

from syned.util.json_tools import load_from_json_file, load_from_json_url

from orangecontrib.syned.util.json_to_canvas import as_beamline, build_canvas


class SynedMenu(oasys_menu.OMenu):  # referenced through the module: the discovery instantiates every OMenu subclass found here
    def __init__(self):
        super().__init__(name="Syned")
        self.addSubMenu("Load SYNED beamline from JSON file...")
        self.addSubMenu("Load SYNED beamline from JSON URL...")

    def executeAction_1(self, action):
        file_name, _ = QFileDialog.getOpenFileName(self.canvas_main_window, "Load SYNED beamline", "", "JSON files (*.json);;All files (*)")
        if file_name: self._load(lambda: load_from_json_file(file_name), file_name)

    def executeAction_2(self, action):
        url, ok = QInputDialog.getText(self.canvas_main_window, "Load SYNED beamline", "URL of the SYNED json file:")
        url = url.strip()
        if ok and url: self._load(lambda: load_from_json_url(url), url)

    def _load(self, loader, source):
        try:
            beamline = as_beamline(loader())
        except Exception as e:
            self.showCriticalMessage("Error reading SYNED json from %s:\n%s" % (source, e))
            return

        document = self.canvas_main_window.current_document()
        scheme   = document.scheme()
        registry = self.canvas_main_window.widget_registry

        def create_node(widget_name, title, position):
            return document.createNewNode(registry.widget(widget_name), title=title, position=position)

        def add_link(source_node, source_channel, sink_node, sink_channel):
            document.addLink(SchemeLink(source_node=source_node, source_channel=source_channel,
                                        sink_node=sink_node, sink_channel=sink_channel))

        try:
            nodes, report = build_canvas(beamline, create_node, scheme.widget_for_node, add_link,
                                         y0=self._free_y(scheme))
        except Exception as e:
            self.showCriticalMessage("Error building the workspace from %s:\n%s" % (source, e))
            return

        text = "%d widget(s) created from\n%s" % (len(nodes), source)
        if report:
            box = QMessageBox(QMessageBox.Warning, "Load SYNED beamline", text + "\n\nSome values need attention.",
                              QMessageBox.Ok, self.canvas_main_window)
            box.setDetailedText("\n".join(report))
            box.exec()
        else:
            QMessageBox.information(self.canvas_main_window, "Load SYNED beamline", text)

    @staticmethod
    def _free_y(scheme, y0=150, dy=150):
        """Place the new row below the existing widgets."""
        ys = [node.position[1] for node in scheme.nodes if node.position is not None]
        return y0 if not ys else max(ys) + dy
