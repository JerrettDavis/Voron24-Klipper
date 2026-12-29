# Serves the 3D guides as a web page at /server/guide/ (Mainsail links to it). Installed by tools/install-extras.sh.
# Moonraker's own file handler sends everything as a download, so a page needs this one. Access rules stay Moonraker's.
import logging
import os

from .application import AuthorizedFileHandler


class Guides:
    def __init__(self, config):
        path = os.path.expanduser(config.get("path", "~/printer_data/guides"))
        if not os.path.isfile(os.path.join(path, "index.html")):
            config.get_server().add_warning(f"[guides]: no guides in {path}. Run tools/install-extras.sh")
            return
        app = config.get_server().lookup_component("application")
        prefix = getattr(app, "_route_prefix", "")
        app.mutable_router.add_handler(f"{prefix}/server/guide/(.*)", AuthorizedFileHandler,
                                       {"path": path, "default_filename": "index.html"})
        logging.info("guides: serving %s", path)


def load_component(config):
    return Guides(config)
