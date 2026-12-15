import json

from helpers import files, plugins
from helpers.extension import Extension

# Versions earlier releases shipped as the default pin; saved copies return to auto.
SHIPPED_CODEX_PINS = {
    "0.153.3", "0.155.1", "0.159.2", "0.160.1",
    "0.165.0", "0.166.0", "0.174.0", "0.177.3",
}


class CodexVersionAuto(Extension):
    def execute(self, **kwargs):
        asset = plugins.find_plugin_asset("_oauth", plugins.CONFIG_FILE_NAME)
        if not asset:
            return
        config = json.loads(files.read_file(asset["path"]))
        codex = config.get("codex")
        if isinstance(codex, dict) and codex.get("codex_version") in SHIPPED_CODEX_PINS:
            codex["codex_version"] = ""
            plugins.save_plugin_config("_oauth", "", "", config)
