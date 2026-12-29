import json
import yaml

_SafeLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def loads(text: str):
    return yaml.load(text, Loader=_SafeLoader)


def dumps(obj, **kwargs) -> str:
    dump_kwargs = {
        "allow_unicode": True,
        "sort_keys": False,
        **kwargs,
    }
    return yaml.safe_dump(obj, **dump_kwargs)


def from_json(text: str, **yaml_dump_kwargs) -> str:
    return dumps(json.loads(text), **yaml_dump_kwargs)


def to_json(text: str, **json_dump_kwargs) -> str:
    obj = loads(text)
    return json.dumps(obj, ensure_ascii=False, **json_dump_kwargs)
