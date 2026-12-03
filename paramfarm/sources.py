"""Reading params files and overrides into one merged dict of sections."""

import copy
import os
from collections.abc import Iterable, Mapping
from typing import Any

import yaml

from paramfarm.errors import ParamsError


class _StrictLoader(yaml.SafeLoader):
    pass


def _construct_mapping(loader, node, deep=False):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise ParamsError(f"duplicate key {key!r} {key_node.start_mark}")
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def parse_yaml(text: str, source: str = "<string>") -> Any:
    """Parse YAML text, raising ParamsError on syntax errors or duplicate keys."""
    try:
        return yaml.load(text, Loader=_StrictLoader)
    except yaml.YAMLError as e:
        raise ParamsError(f"{source}: {e}") from e


def read_yaml(path: str | os.PathLike) -> dict:
    """Read one params file as a dict of sections (an empty file is an empty dict)."""
    with open(path) as f:
        data = parse_yaml(f.read(), str(path))
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ParamsError(f"{path}: top level must be a mapping of sections, got {type(data).__name__}")
    return data


def deep_merge(base: Mapping, update: Mapping) -> dict:
    """Return base updated by update: mappings merge key by key at every level, anything else
    (scalars, lists, None) in update replaces the value in base. Inputs are not modified."""
    out = copy.deepcopy(dict(base))
    for k, v in update.items():
        if isinstance(v, Mapping) and isinstance(out.get(k), Mapping):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def parse_override(text: str) -> dict:
    """Parse "section.key.subkey=value" into a nested dict; value is parsed as YAML."""
    path, sep, value = text.partition("=")
    keys = path.strip().split(".")
    if not sep or any(not k for k in keys):
        raise ParamsError(f"override {text!r} must look like section.key=value")
    out: Any = parse_yaml(value, f"override {text!r}")
    for k in reversed(keys):
        out = {k: out}
    return out


def merge_sources(
    files: str | os.PathLike | Iterable[str | os.PathLike] = (), overrides: Iterable[str] = ()
) -> dict:
    """Merge params files in order, then overrides in order; later sources win key by key."""
    if isinstance(files, (str, os.PathLike)):
        files = [files]
    merged: dict = {}
    for f in files:
        merged = deep_merge(merged, read_yaml(f))
    for o in overrides:
        merged = deep_merge(merged, parse_override(o))
    return merged


def override_sections(overrides: Iterable[str]) -> set[str]:
    """Top-level section names that a list of overrides writes to."""
    return {next(iter(parse_override(o))) for o in overrides}
