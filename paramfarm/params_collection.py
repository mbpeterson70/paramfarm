import dataclasses
import difflib
import logging
import os
import typing
from collections.abc import Iterable, Mapping
from typing import Any

import yaml

from paramfarm.errors import ParamsError
from paramfarm.params_base import Files, ParamsBase
from paramfarm.sources import merge_sources, override_sections

log = logging.getLogger("paramfarm")


class ParamsCollection:
    """Mixin for a @dataclass holding every params object a pipeline uses, all loaded at once.

    Each field is a ParamsBase class whose params_key equals the field name, or a nested
    ParamsCollection whose sections are merged into this one. Sections in the files that no member
    reads are an error unless allow_extras is set; overrides must always target a member's section.
    """

    @classmethod
    def members(cls) -> dict[str, type]:
        """Field name -> member class, after checking the collection is declared correctly."""
        if not dataclasses.is_dataclass(cls):
            raise ParamsError(f"{cls.__name__} must be a @dataclass")
        hints = typing.get_type_hints(cls)
        out = {}
        for f in dataclasses.fields(cls):
            tp = hints[f.name]
            if isinstance(tp, type) and issubclass(tp, ParamsBase):
                if tp.section_key() != f.name:
                    raise ParamsError(
                        f"{cls.__name__}.{f.name}: field name must equal {tp.__name__}.params_key "
                        f"({tp.section_key()!r})"
                    )
            elif not (isinstance(tp, type) and issubclass(tp, ParamsCollection)):
                raise ParamsError(
                    f"{cls.__name__}.{f.name}: must be a ParamsBase or ParamsCollection, got {tp!r}"
                )
            out[f.name] = tp
        return out

    @classmethod
    def sections(cls) -> dict[str, type]:
        """Every section read by this collection and its nested collections -> its ParamsBase class."""
        out: dict[str, type] = {}
        for tp in cls.members().values():
            sub = tp.sections() if issubclass(tp, ParamsCollection) else {tp.section_key(): tp}
            for key, c in sub.items():
                if out.setdefault(key, c) is not c:
                    raise ParamsError(
                        f"{cls.__name__}: section {key!r} is read by both {out[key].__name__} and {c.__name__}"
                    )
        return out

    @classmethod
    def from_merged(cls, merged: Mapping[str, Any], allow_extras: bool = False):
        """Build every member from an already merged dict of sections."""
        known = cls.sections()
        extras = sorted(set(merged) - set(known))
        if extras:
            msg = "; ".join(
                f"{k!r}"
                + (
                    f" (did you mean {m[0]!r}?)"
                    if (m := difflib.get_close_matches(str(k), known, n=1))
                    else ""
                )
                for k in extras
            )
            if not allow_extras:
                raise ParamsError(
                    f"{cls.__name__}: params section(s) {msg} are not read by this pipeline "
                    f"(sections read: {sorted(known)}); pass allow_extras to ignore them"
                )
            log.warning("%s: ignoring params section(s) %s", cls.__name__, msg)
        return cls._build(merged)

    @classmethod
    def _build(cls, merged: Mapping[str, Any]):
        return cls(
            **{
                name: tp._build(merged) if issubclass(tp, ParamsCollection) else tp.from_merged(merged)
                for name, tp in cls.members().items()
            }
        )

    @classmethod
    def load(cls, files: Files = (), overrides: Iterable[str] = (), allow_extras: bool = False):
        """Load from params files (later files override earlier ones key by key), then overrides
        like "section.key=value"."""
        overrides = list(overrides)
        stray = override_sections(overrides) - set(cls.sections())
        if stray:
            raise ParamsError(
                f"overrides target section(s) {sorted(stray)} that {cls.__name__} does not read"
            )
        return cls.from_merged(merge_sources(files, overrides), allow_extras=allow_extras)

    def params(self) -> dict[str, ParamsBase]:
        """Section key -> the loaded params object, including nested collections' members."""
        out: dict[str, ParamsBase] = {}
        for name in self.members():
            v = getattr(self, name)
            out.update(v.params() if isinstance(v, ParamsCollection) else {name: v})
        return out

    def as_dict(self) -> dict:
        """Every section's resolved values as YAML-safe builtins."""
        return {k: p.as_dict() for k, p in self.params().items()}

    def to_yaml(self, path: str | os.PathLike) -> None:
        """Write the resolved params of every section (defaults included), loadable with load()."""
        with open(path, "w") as f:
            yaml.safe_dump(self.as_dict(), f, sort_keys=False)
