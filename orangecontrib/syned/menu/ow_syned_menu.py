from syned_gui.json_loading import load_menu  # the module, not the class: OASYS creates every menu class found here


class SynedMenu(load_menu.JsonLoadMenu):
    """Syned > Load SYNED beamline from JSON file(s)/URL...: widgets of every add-on (see syned_gui.json_loading)."""
    def __init__(self):
        super().__init__(name="Syned", kind="SYNED")
