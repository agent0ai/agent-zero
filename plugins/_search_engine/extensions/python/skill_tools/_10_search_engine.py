from helpers.extension import Extension
from helpers.skill_tools import SkillTool


def _search_engine(**kwargs):
    from plugins._search_engine.helpers.search_handler import SearchEngine

    return SearchEngine(**kwargs)


_BINDING = SkillTool("_search_engine", "web-search", _search_engine)


class RegisterSearchEngine(Extension):
    def execute(self, bindings: dict, **kwargs):
        bindings["search_engine"] = _BINDING
