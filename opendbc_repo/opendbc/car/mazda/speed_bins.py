"""Speed-binned torque seeds for the ZoomPilot steering controller (by Zeph Leggett; torque_data/speed_dependent.toml)."""
import functools
import os
import tomllib

from opendbc.car.common.basedir import BASEDIR
from opendbc.car.mazda.values import MazdaFlags

SPEED_DEP_PATH = os.path.join(BASEDIR, 'torque_data', 'speed_dependent.toml')


@functools.cache
def get_speed_dep_config() -> dict:
  """speed_dependent.toml, with each 'substitute' entry resolved to the table it borrows (its own keys override)."""
  with open(SPEED_DEP_PATH, 'rb') as f:
    cfg = tomllib.load(f)
  for name, entry in cfg.items():
    if 'substitute' in entry:
      cfg[name] = {**cfg[entry['substitute']], **{k: v for k, v in entry.items() if k != 'substitute'}}
  return cfg


def get_speed_dep_config_for_car(CP) -> dict:
  """This car's speed-bin table, {} when it has none. The seeds are delivered torque on the steer-to-zero EPS's
  model steering, so a car not running it gets none."""
  if CP.brand != 'mazda' or not (int(CP.flags) & int(MazdaFlags.STEER_TO_ZERO_EPS)) or CP.lateralTuning.which() != 'torque':
    return {}
  cfg = get_speed_dep_config().get(str(CP.carFingerprint), {})
  if 'speed_bp' not in cfg:
    return {}
  n_bins = len(cfg['speed_bp'])
  if len(cfg.get('laf_bp', ())) != n_bins or len(cfg.get('friction_bp', ())) != n_bins:
    raise ValueError(f'speed_dependent.toml: {CP.carFingerprint} bin lists differ in length')
  return dict(cfg)


def speed_bins_supported(CP) -> bool:
  return bool(get_speed_dep_config_for_car(CP))
