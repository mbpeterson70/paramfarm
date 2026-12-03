import argparse
import logging
from dataclasses import dataclass
from typing import ClassVar

import pytest

from paramfarm import ParamsBase, ParamsCollection, ParamsError, add_params_arguments, load_from_args


@dataclass
class Vpr(ParamsBase):
    params_key: ClassVar[str] = "vpr"
    method: str = "anyloc"
    top_k: int = 1


@dataclass
class Matcher(ParamsBase):
    params_key: ClassVar[str] = "matcher"
    thresh_px: float = 4.0


@dataclass
class Graph(ParamsBase):
    params_key: ClassVar[str] = "pose_graph"
    kernel: str = "cauchy"


@dataclass
class FrontEnd(ParamsCollection):
    vpr: Vpr
    matcher: Matcher


@dataclass
class Pipeline(ParamsCollection):
    front_end: FrontEnd
    pose_graph: Graph


def write(tmp_path, text, name="p.yaml"):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_loads_every_member_including_nested_collections(tmp_path):
    p = Pipeline.load(write(tmp_path, "vpr:\n  top_k: 5\npose_graph:\n  kernel: gnc\n"))
    assert p.front_end.vpr.top_k == 5
    assert p.front_end.matcher == Matcher()
    assert p.pose_graph.kernel == "gnc"


def test_section_names_are_flattened_across_nested_collections():
    assert set(Pipeline.sections()) == {"vpr", "matcher", "pose_graph"}


def test_field_name_must_equal_params_key():
    @dataclass
    class Renamed(ParamsCollection):
        retrieval: Vpr

    with pytest.raises(ParamsError, match="field name must equal Vpr.params_key"):
        Renamed.load()


def test_member_must_be_a_params_class():
    @dataclass
    class Bad(ParamsCollection):
        vpr: int

    with pytest.raises(ParamsError, match="must be a ParamsBase or ParamsCollection"):
        Bad.load()


def test_two_classes_reading_one_section_is_an_error():
    @dataclass
    class OtherVpr(ParamsBase):
        params_key: ClassVar[str] = "vpr"
        x: int = 0

    @dataclass
    class Sub(ParamsCollection):
        vpr: OtherVpr

    @dataclass
    class Clash(ParamsCollection):
        vpr: Vpr
        sub: Sub

    with pytest.raises(ParamsError, match="read by both"):
        Clash.load()


def test_same_class_in_two_nested_collections_shares_its_section(tmp_path):
    @dataclass
    class A(ParamsCollection):
        vpr: Vpr

    @dataclass
    class B(ParamsCollection):
        vpr: Vpr

    @dataclass
    class Both(ParamsCollection):
        a: A
        b: B

    p = Both.load(write(tmp_path, "vpr:\n  top_k: 3\n"))
    assert p.a.vpr == p.b.vpr == Vpr(top_k=3)


def test_section_no_member_reads_is_an_error_that_suggests_the_closest(tmp_path):
    with pytest.raises(ParamsError, match=r"'vrp' \(did you mean 'vpr'\?\)"):
        Pipeline.load(write(tmp_path, "vrp:\n  top_k: 5\n"))


def test_allow_extras_ignores_unread_sections_with_a_warning(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="paramfarm"):
        p = Pipeline.load(write(tmp_path, "vpr:\n  top_k: 2\nlabeler:\n  a: 1\n"), allow_extras=True)
    assert p.front_end.vpr.top_k == 2
    assert "ignoring params section(s) 'labeler'" in caplog.text


def test_allow_extras_does_not_relax_checks_inside_read_sections(tmp_path):
    with pytest.raises(ParamsError, match="unknown key"):
        Pipeline.load(write(tmp_path, "vpr:\n  topk: 2\n"), allow_extras=True)


def test_override_for_unread_section_is_an_error_even_with_allow_extras():
    with pytest.raises(ParamsError, match="does not read"):
        Pipeline.load(overrides=["vrp.top_k=5"], allow_extras=True)


def test_overrides_reach_nested_members(tmp_path):
    p = Pipeline.load(write(tmp_path, "vpr:\n  top_k: 2\n"), overrides=["vpr.top_k=7", "matcher.thresh_px=2"])
    assert p.front_end.vpr.top_k == 7 and p.front_end.matcher.thresh_px == 2.0


def test_resolved_yaml_has_every_section_and_reloads_identically(tmp_path):
    p = Pipeline.load(write(tmp_path, "vpr:\n  top_k: 4\n"), overrides=["pose_graph.kernel=gnc"])
    p.to_yaml(tmp_path / "resolved_params.yaml")
    assert set(p.as_dict()) == {"vpr", "matcher", "pose_graph"}
    assert p.as_dict()["matcher"] == {"thresh_px": 4.0}
    assert Pipeline.load(tmp_path / "resolved_params.yaml") == p


def test_params_maps_sections_to_loaded_objects():
    p = Pipeline.load()
    assert p.params() == {"vpr": Vpr(), "matcher": Matcher(), "pose_graph": Graph()}


def test_cli_arguments(tmp_path):
    f1 = write(tmp_path, "vpr:\n  top_k: 2\n", "base.yaml")
    f2 = write(tmp_path, "vpr:\n  method: salad\nextra:\n  a: 1\n", "robot.yaml")
    ap = argparse.ArgumentParser()
    add_params_arguments(ap)
    args = ap.parse_args(["-p", str(f1), str(f2), "--set", "vpr.top_k=9", "--allow-extra-params"])
    p = load_from_args(Pipeline, args)
    assert p.front_end.vpr == Vpr(method="salad", top_k=9)
    with pytest.raises(ParamsError):
        load_from_args(Pipeline, ap.parse_args(["-p", str(f1), str(f2)]))
