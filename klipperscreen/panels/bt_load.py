# KlipperScreen > BoxTurtle > Load lane
from panels.bt_lanes import LanePanel


class Panel(LanePanel):
    def __init__(self, screen, title, **kwargs):
        super().__init__(screen, title or "Load lane", **kwargs)

    def pressed(self, button, gate):
        self.run(f"BT_LOAD GATE={gate}")
