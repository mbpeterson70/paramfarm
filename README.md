# paramfarm

Python package for loading overridable YAML params into strictly type-checked dataclasses.

## Example: a wheeled robot's low-level controller

```python
from dataclasses import dataclass, field
from typing import ClassVar

from paramfarm import ParamsBase, ParamsCollection


@dataclass
class DriveParams(ParamsBase):
    params_key: ClassVar[str] = "drive"
    wheel_radius_m: float = 0.1
    wheel_distance_m: float = 0.5
    max_wheel_speed_rad_s: float = 10.0


@dataclass
class PidGains:
    kp: float = 1.0
    ki: float = 0.0
    kd: float = 0.0


@dataclass
class ControllerParams(ParamsBase):
    params_key: ClassVar[str] = "controller"
    rate_hz: float = 50.0
    heading_pid: PidGains = field(default_factory=PidGains)


@dataclass
class RobotParams(ParamsCollection):
    drive: DriveParams
    controller: ControllerParams
```

`defaults.yaml`, shared by every robot:

```yaml
drive:
  wheel_radius_m: 0.1
  wheel_distance_m: 0.5
controller:
  rate_hz: 50
  heading_pid: {kp: 2.0, ki: 0.1, kd: 0.05}
```

`big_robot.yaml`, only what differs for one robot:

```yaml
drive:
  wheel_distance_m: 0.8
controller:
  heading_pid:
    kp: 1.5
```

```python
p = RobotParams.load(["defaults.yaml", "big_robot.yaml"], overrides=["controller.rate_hz=100"])

p.drive.wheel_distance_m     # 0.8   from big_robot.yaml
p.drive.wheel_radius_m       # 0.1   from defaults.yaml
p.controller.heading_pid     # PidGains(kp=1.5, ki=0.1, kd=0.05)
p.controller.rate_hz         # 100.0 from the override

p.to_yaml("run/resolved_params.yaml")   # every value actually used, defaults included
```

A typo fails at load time instead of silently using a default:

```
paramfarm.errors.ParamsError: drive: unknown key(s) 'wheel_distnace_m' (did you mean 'wheel_distance_m'?).
DriveParams fields: ['max_wheel_speed_rad_s', 'wheel_distance_m', 'wheel_radius_m']
```

From the command line:

```python
import argparse

from paramfarm import add_params_arguments, load_from_args

parser = argparse.ArgumentParser()
add_params_arguments(parser)
p = load_from_args(RobotParams, parser.parse_args())
```
```bash
python drive.py -p defaults.yaml big_robot.yaml --set controller.rate_hz=100
```

## Rules

- Files merge in order, key by key at every level; lists and scalars are replaced; overrides
  (`section.key=value`, value parsed as YAML) apply last.
- Each `ParamsBase` reads the section named by its `params_key`. A missing section gives the
  defaults. A present section is strict: unknown keys, values that don't match the annotations and
  errors from `__post_init__` raise `ParamsError`.
- A `ParamsCollection` field's name must equal its member's `params_key`. Sections no member reads
  are an error unless `allow_extras=True` (`--allow-extra-params`).
- `pathlib.Path` fields expand `~` and `$VARS` (an unset variable is an error).

The tests are the specification (see Development below).

## Development

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```
