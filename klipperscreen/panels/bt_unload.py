# KlipperScreen > BoxTurtle > Unload lane
from panels.bt_lanes import LanePanel, lane_name


class Panel(LanePanel):
    def __init__(self, screen, title, **kwargs):
        super().__init__(screen, title or "Unload lane", **kwargs)

    def pressed(self, button, gate):
        self.run(f"BT_UNLOAD GATE={gate}", f"Rewind {lane_name(gate)} onto its spool?")
