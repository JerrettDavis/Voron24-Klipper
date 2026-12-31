from panels.simple_hub import MORE, HubPanel


class Panel(HubPanel):
    groups = MORE

    def __init__(self, screen, title):
        super().__init__(screen, title or "More")
