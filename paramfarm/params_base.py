import dataclasses
import logging
import os
from collections.abc import Iterable, Mapping
from typing import Any, ClassVar

import yaml

from paramfarm.conversion import build_dataclass, to_plain
from paramfarm.errors import ParamsError
from paramfarm.sources import merge_sources, override_sections

log = logging.getLogger("paramfarm")

Files = str | os.PathLike | Iterable[str | os.PathLike]


class ParamsBase:
    """Mixin for a @dataclass of params read from the YAML section named by the class's params_key.

    A missing (or empty) section gives the defaults. A present section is strict: unknown keys,
    values that don't match the field annotations and errors raised in __post_init__ all raise
    ParamsError. Fields annotated as pathlib.Path have ~ and $VARS expanded.
    """

    params_key: ClassVar[str | None] = None

    @classmethod
    def section_key(cls) -> str:
        """The YAML section this class reads, after checking the class is declared correctly."""
        if not dataclasses.is_dataclass(cls):
            raise ParamsError(f"{cls.__name__} must be a @dataclass")
        if "params_key" in {f.name for f in dataclasses.fields(cls)}:
            raise ParamsError(f"{cls.__name__}.params_key must be declared as ClassVar[str]")
        if not isinstance(cls.params_key, str) or not cls.params_key:
            raise ParamsError(f"{cls.__name__} must set params_key: ClassVar[str]")
        return cls.params_key

    @classmethod
    def from_dict(cls, section: Mapping[str, Any] | None):
        """Build from the contents of this class's section (None or {} gives the defaults)."""
        return build_dataclass(cls, dict(section or {}), cls.section_key())

    @classmethod
    def from_merged(cls, merged: Mapping[str, Any]):
        """Build from an already merged dict of sections."""
        key = cls.section_key()
        if key not in merged:
            log.info("params section %r not given; using %s defaults", key, cls.__name__)
        return cls.from_dict(merged.get(key))

    @classmethod
    def load(cls, files: Files = (), overrides: Iterable[str] = ()):
        """Load from params files (later files override earlier ones key by key), then overrides
        like "section.key=value". Sections for other classes are ignored, but an override must
        target this class's section."""
        overrides = list(overrides)
        stray = override_sections(overrides) - {cls.section_key()}
        if stray:
            raise ParamsError(
                f"overrides target section(s) {sorted(stray)} that {cls.__name__} does not read"
            )
        return cls.from_merged(merge_sources(files, overrides))

    def as_dict(self) -> dict:
        """Field values as YAML-safe builtins."""
        return to_plain(self)

    def to_yaml(self, path: str | os.PathLike) -> None:
        """Write {params_key: values}, loadable again with load()."""
        with open(path, "w") as f:
            yaml.safe_dump({self.section_key(): self.as_dict()}, f, sort_keys=False)
