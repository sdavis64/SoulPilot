"""Speed-binned torque learning, ported from zoompilot (Copyright (c) 2026-, Zeph Leggett, MIT) by way of StarPilot-NV.

Each speed bin runs torqued's total-least-squares fit on the quality-filtered points that fall in its
speed range and holds its own latAccelFactor and friction. Bins and seeds come from opendbc's
speed_dependent.toml. It runs only while the ZoomPilot steering controller is selected
(controller_selection.speed_bins_selected).

No new message: while the bins run, torqued publishes lateralTorqueParameters' filtered latAccelFactor
and friction as the bins interpolated at the current speed, and controlsd applies them as it would the
global fit. The global fit and its LiveTorqueParameters cache are untouched. The bin cache (restore
key, seed version, centers, values, decays and point buckets) is a numpy file of its own.
"""
import functools
import json
import os
import zipfile
from typing import NamedTuple

import numpy as np

from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_MDL
from openpilot.common.swaglog import cloudlog
from openpilot.common.hardware import PC
from openpilot.common.hardware.hw import Paths

SPEED_BINS_CACHE_PATH = os.path.join(Paths.comma_home(), "torque_speed_bins.npz") if PC else "/data/torque_speed_bins.npz"
CACHE_FORMAT = 1
# the first bin's lower edge without the table's own min_speed, and the last bin's upper edge
DEFAULT_MIN_SPEED = 5.0
DEFAULT_MAX_SPEED = 40.0


def _torqued():
  # torqued imports this module, so its names resolve at call time
  from openpilot.selfdrive.locationd import torqued
  return torqued


def fit_torque_points(points):
  """torqued's estimate_params on one point set ([steer, 1, lateral accel] rows): the TLS slope
  (latAccelFactor), its offset and the spread friction. Raises LinAlgError as the SVD does."""
  torqued = _torqued()
  _, _, v = np.linalg.svd(points, full_matrices=False)
  slope, offset = -v.T[0:2, 2] / v.T[2, 2]
  _, spread = np.matmul(points[:, [0, 2]], torqued.slope2rot(slope)).T
  return slope, offset, np.std(spread) * torqued.FRICTION_FACTOR


def centers_to_bounds(centers, min_speed=None):
  """Bin bounds at the midpoints between consecutive centers; the outer edges take min_speed (5 m/s
  when the table sets none) and 40 m/s."""
  bounds = []
  for i, c in enumerate(centers):
    lo = (DEFAULT_MIN_SPEED if min_speed is None else min_speed) if i == 0 else (centers[i - 1] + c) / 2
    hi = DEFAULT_MAX_SPEED if i == len(centers) - 1 else (c + centers[i + 1]) / 2
    bounds.append((lo, hi))
  return bounds


def within_bounds(vals, bounds):
  """Per bin, whether its value is finite and inside its (lo, hi) clip range, with a float32 rounding step of slack."""
  vals = np.asarray(vals, dtype=float)
  lo, hi = np.asarray(bounds, dtype=float).T
  tol = 1e-5 * np.maximum(np.abs(hi), 1.0)
  return np.isfinite(vals) & (vals >= lo - tol) & (vals <= hi + tol)


def interpolate_bins(v_ego, centers, lafs, frictions):
  """latAccelFactor and friction at v_ego, or None for anything but a complete, finite, positive, increasing table."""
  if not centers or len(lafs) != len(centers) or len(frictions) != len(centers):
    return None
  values = np.asarray(list(centers) + list(lafs) + list(frictions), dtype=float)
  if not np.all(np.isfinite(values)) or min(lafs) <= 0 or min(frictions) < 0 or np.any(np.diff(centers) <= 0) or not np.isfinite(v_ego):
    return None
  return float(np.interp(v_ego, centers, lafs)), float(np.interp(v_ego, centers, frictions))


def cache_restore_key(CP):
  """Identifies the car and tune a bin cache was learned on."""
  torqued = _torqued()
  key = torqued.TorqueEstimator.get_restore_key(CP, torqued.VERSION)
  return json.dumps([str(key[0]), str(key[1]), None if key[2] is None else float(key[2]),
                     None if key[3] is None else float(key[3]), int(key[4]), CACHE_FORMAT])


class SavedSpeedBin(NamedTuple):
  low: float  # m/s
  high: float  # m/s
  seed_factor: float
  seed_friction: float
  factor: float
  friction: float
  learned: bool  # fitted at least once; until then the bin holds its seed
  percent: int  # progress to the first fit


@functools.lru_cache(maxsize=1)
def _read_saved_bins(path, stamp, restore_key, seed_version, centers, seeds):
  """Per bin (factor, friction, learned, percent), or None without a usable cache. stamp makes a rewritten file a new read."""
  torqued = _torqued()
  n_bins = len(centers)
  try:
    with np.load(path, allow_pickle=False) as cache:
      stored, lafs, frictions, decays = (np.asarray(cache[name], dtype=float) for name in ('centers', 'lafs', 'frictions', 'decays'))
      if (str(cache['restore_key']) != restore_key or int(cache['seed_version']) != seed_version or
          any(values.shape != (n_bins,) for values in (stored, lafs, frictions, decays)) or not np.allclose(stored, centers, atol=0.01)):
        return None
      steers = [np.asarray(cache[f'points_{i}'], dtype=float).reshape(-1, 2)[:, 0] for i in range(n_bins)]
  except (OSError, EOFError, KeyError, TypeError, ValueError, zipfile.BadZipFile):
    return None
  ok = (within_bounds(lafs, [((1 - torqued.FACTOR_SANITY) * f, (1 + torqued.FACTOR_SANITY) * f) for f, _ in seeds])
        & within_bounds(frictions, [((1 - torqued.FRICTION_SANITY) * r, (1 + torqued.FRICTION_SANITY) * r) for _, r in seeds])
        & np.isfinite(decays))
  needed = np.maximum(torqued.MIN_BUCKET_POINTS // n_bins, 1)
  bins = []
  for i, steer in enumerate(steers):
    counts = np.array([np.count_nonzero((steer >= lo) & (steer < hi)) for lo, hi in torqued.STEER_BUCKET_BOUNDS])
    # PointBuckets.get_valid_percent
    percent = int((min(counts.sum() / needed.sum(), 1) + min((counts / needed).min(), 1)) * 50)
    values = (float(lafs[i]), float(frictions[i])) if ok[i] else seeds[i]
    # update_speed_bins raises a bin's decay with every fit
    bins.append((*values, bool(ok[i] and decays[i] > torqued.MIN_FILTER_DECAY), percent))
  return tuple(bins)


def read_saved_speed_bins(CP, path=None) -> tuple[SavedSpeedBin, ...]:
  """The bins as torqued last saved them, for display. Same checks as restore_speed_bins: a bin torqued would reseed
  shows its seed. Empty when the car has no speed-bin table."""
  from opendbc.car.mazda.speed_bins import get_speed_dep_config_for_car
  cfg = get_speed_dep_config_for_car(CP)
  if not cfg:
    return ()
  centers = tuple(float(c) for c in cfg['speed_bp'])
  seeds = tuple((float(f), float(r)) for f, r in zip(cfg['laf_bp'], cfg['friction_bp'], strict=True))
  path = SPEED_BINS_CACHE_PATH if path is None else path
  saved = None
  try:
    stat = os.stat(path)
    saved = _read_saved_bins(path, (stat.st_mtime_ns, stat.st_size, stat.st_ino), cache_restore_key(CP),
                             int(cfg.get('seed_version', 0)), centers, seeds)
  except OSError:
    pass  # nothing saved yet
  if saved is None:
    saved = tuple((*seed, False, 0) for seed in seeds)
  return tuple(SavedSpeedBin(*bounds, *seed, *values)
               for bounds, seed, values in zip(centers_to_bounds(centers, cfg.get('min_speed')), seeds, saved, strict=True))


class SpeedBinLearner:
  """Mixed into TorqueEstimator, which must have set CP, factor_sanity, friction_sanity, min_bucket_points
  and fit_points before init_speed_bins runs."""
  speed_binned = False

  def init_speed_bins(self, enabled, cache_path=None):
    self.speed_bins_cache_path = SPEED_BINS_CACHE_PATH if cache_path is None else cache_path
    if not enabled:
      return
    from opendbc.car.mazda.speed_bins import get_speed_dep_config_for_car
    cfg = get_speed_dep_config_for_car(self.CP)
    self.speed_binned = 'speed_bp' in cfg
    if not self.speed_binned:
      return

    # bumped with a seed refresh to retire every cache learned under the old seeds
    self.speed_dep_seed_version = int(cfg.get('seed_version', 0))
    self.speed_bin_centers = [float(c) for c in cfg['speed_bp']]
    self.speed_bin_bounds = centers_to_bounds(self.speed_bin_centers, cfg.get('min_speed'))
    n_bins = len(self.speed_bin_centers)

    self.speed_bin_points = [self._make_speed_bin_bucket() for _ in range(n_bins)]
    # a bin with points since its last fit: a full bin's length stops changing while its ring
    # buffers keep turning over, so the length cannot mark new data
    self._speed_bin_dirty = [True] * n_bins
    self.speed_bin_valid = [False] * n_bins

    ref_lafs = [float(x) for x in cfg['laf_bp']]
    ref_frictions = [float(x) for x in cfg['friction_bp']]
    self.speed_bin_decays = [_torqued().MIN_FILTER_DECAY] * n_bins
    self.speed_bin_filtered = [
      {'latAccelFactor': FirstOrderFilter(ref_lafs[i], self.speed_bin_decays[i], DT_MDL),
       'frictionCoefficient': FirstOrderFilter(ref_frictions[i], self.speed_bin_decays[i], DT_MDL)}
      for i in range(n_bins)
    ]
    # the fits are clipped to +-sanity of the seed, as torqued clips its global fit
    self.speed_bin_lat_accel_factor_bounds = [((1.0 - self.factor_sanity) * f, (1.0 + self.factor_sanity) * f) for f in ref_lafs]
    self.speed_bin_friction_bounds = [((1.0 - self.friction_sanity) * f, (1.0 + self.friction_sanity) * f) for f in ref_frictions]
    self.restore_speed_bins()

  def speed_bins_restore_key(self):
    return cache_restore_key(self.CP)

  def _make_speed_bin_bucket(self):
    """One speed bin's buckets. Each bin sees a fraction of the data, so the per-bucket minimums are
    the global learner's divided by the bin count."""
    torqued = _torqued()
    scaled_min = np.maximum(np.asarray(self.min_bucket_points) // len(self.speed_bin_centers), 1)
    return torqued.TorqueBuckets(x_bounds=torqued.STEER_BUCKET_BOUNDS,
                                 min_points=scaled_min,
                                 min_points_total=int(scaled_min.sum()),
                                 points_per_bucket=torqued.POINTS_PER_BUCKET,
                                 rowsize=3)

  def add_speed_bin_point(self, steer, lateral_acc, vego):
    """Routes a quality-filtered point from handle_log to its speed bin."""
    if not self.speed_binned:
      return
    for i, (lo, hi) in enumerate(self.speed_bin_bounds):
      if lo <= vego < hi:
        self.speed_bin_points[i].add_point(steer, lateral_acc)
        self._speed_bin_dirty[i] = True
        break

  def restore_speed_bins(self):
    """Restores the per-bin values, decays and points from the bin cache when it carries this car's restore
    key (fingerprint, tuning type, offline seeds, torqued VERSION), this table's seed_version and its bin
    centers. Each bin is judged on its own: one whose value is non-finite or outside its clip range falls
    back to its seed at MIN decay while the rest restore. Points that fail their own checks are skipped."""
    path = self.speed_bins_cache_path
    if not os.path.isfile(path):
      cloudlog.info("speed-dep: no bin cache, starting from the seeds")
      return
    try:
      torqued = _torqued()
      with np.load(path, allow_pickle=False) as cache:
        if str(cache['restore_key']) != self.speed_bins_restore_key():
          cloudlog.info("speed-dep: bin cache restore key mismatch, starting from the seeds")
          return
        if int(cache['seed_version']) != self.speed_dep_seed_version:
          cloudlog.info("speed-dep: seed version changed, starting from the seeds")
          return
        n_bins = len(self.speed_bin_centers)
        centers = np.asarray(cache['centers'], dtype=float)
        if centers.shape != (n_bins,) or not np.allclose(centers, self.speed_bin_centers, atol=0.01):
          cloudlog.info("speed-dep: bin centers changed, starting from the seeds")
          return
        lafs = np.asarray(cache['lafs'], dtype=float)
        frictions = np.asarray(cache['frictions'], dtype=float)
        decays = np.asarray(cache['decays'], dtype=float)
        if lafs.shape != (n_bins,) or frictions.shape != (n_bins,) or decays.shape != (n_bins,):
          cloudlog.info("speed-dep: cache bin count mismatch, starting from the seeds")
          return
        points = [np.asarray(cache[f'points_{i}'], dtype=float) for i in range(n_bins)]

      bin_ok = (within_bounds(lafs, self.speed_bin_lat_accel_factor_bounds)
                & within_bounds(frictions, self.speed_bin_friction_bounds) & np.isfinite(decays))
      if not bin_ok.all():
        cloudlog.warning(f"speed-dep: cached bins {np.flatnonzero(~bin_ok).tolist()} invalid or outside sanity bounds, reseeding them")
      for i in np.flatnonzero(bin_ok):
        self.speed_bin_filtered[i]['latAccelFactor'].x = float(lafs[i])
        self.speed_bin_filtered[i]['frictionCoefficient'].x = float(frictions[i])
        # torqued only writes a decay inside this range; the clip guards a hand-edited cache
        self.speed_bin_decays[i] = float(np.clip(decays[i], torqued.MIN_FILTER_DECAY, torqued.MAX_FILTER_DECAY))
      for filters, bin_decay in zip(self.speed_bin_filtered, self.speed_bin_decays, strict=True):
        filters['latAccelFactor'].update_alpha(bin_decay)
        filters['frictionCoefficient'].update_alpha(bin_decay)

      if all(p.ndim == 2 and p.shape[1] == 2 and np.all(np.isfinite(p)) for p in points if p.size):
        for i, bin_points in enumerate(points):
          if bin_points.size:
            self.speed_bin_points[i].load_points(bin_points.tolist())
      else:
        cloudlog.warning("speed-dep: cached bin points malformed, points not restored")
      cloudlog.info("speed-dep: restored speed-bin torque params from cache")
    except Exception:
      cloudlog.exception("speed-dep: failed to restore bin cache")

  def update_speed_bins(self):
    """Independent fit per bin. As torqued filters its global fit, a bin is fit and filtered only once it is
    valid, so until then it holds its seed (or the value restored from its cache). A bin that goes NaN is
    reset, as torqued resets its global fit."""
    if not self.speed_binned:
      return
    torqued = _torqued()
    for i, bucket in enumerate(self.speed_bin_points):
      if not bucket.is_valid():
        self.speed_bin_valid[i] = False
        continue
      if not self._speed_bin_dirty[i]:
        self.speed_bin_valid[i] = True
        continue

      points = bucket.get_points(self.fit_points)
      try:
        slope, _, friction_coeff = fit_torque_points(points)  # slope = latAccelFactor
        if np.isfinite(slope) and np.isfinite(friction_coeff):
          factor_lo, factor_hi = self.speed_bin_lat_accel_factor_bounds[i]
          fric_lo, fric_hi = self.speed_bin_friction_bounds[i]
          self.speed_bin_decays[i] = min(self.speed_bin_decays[i] + DT_MDL, torqued.MAX_FILTER_DECAY)  # slow down filter over time
          self.speed_bin_filtered[i]['latAccelFactor'].update(np.clip(slope, factor_lo, factor_hi))
          self.speed_bin_filtered[i]['latAccelFactor'].update_alpha(self.speed_bin_decays[i])
          self.speed_bin_filtered[i]['frictionCoefficient'].update(np.clip(friction_coeff, fric_lo, fric_hi))
          self.speed_bin_filtered[i]['frictionCoefficient'].update_alpha(self.speed_bin_decays[i])
          self._speed_bin_dirty[i] = False
          self.speed_bin_valid[i] = True
          continue
      except np.linalg.LinAlgError:
        pass

      cloudlog.warning(f"speed-dep: bin {i} produced NaN with valid data, resetting bin")
      self.speed_bin_points[i] = self._make_speed_bin_bucket()
      self.speed_bin_decays[i] = torqued.MIN_FILTER_DECAY
      self._speed_bin_dirty[i] = True
      self.speed_bin_valid[i] = False

  def speed_bin_values(self):
    return ([float(f['latAccelFactor'].x) for f in self.speed_bin_filtered],
            [float(f['frictionCoefficient'].x) for f in self.speed_bin_filtered])

  def apply_speed_bins(self, msg, v_ego):
    """Replaces the published filtered latAccelFactor and friction with the bins at v_ego and marks the
    parameters for use. Leaves the message as the global fit when the bins are off or unusable."""
    if not self.speed_binned:
      return msg
    lafs, frictions = self.speed_bin_values()
    values = interpolate_bins(v_ego, self.speed_bin_centers, lafs, frictions)
    if values is None:
      return msg
    ltp = msg.lateralTorqueParameters
    ltp.useParams = True
    ltp.latAccelFactorFiltered, ltp.frictionCoefficientFiltered = values
    ltp.latAccelOffsetFiltered = 0.0
    return msg

  def speed_bins_snapshot(self):
    """What the cache write needs, taken on torqued's loop as numpy copies; None when the bins are off."""
    if not self.speed_binned:
      return None
    lafs, frictions = self.speed_bin_values()
    return {
      'restore_key': np.array(self.speed_bins_restore_key()),
      'seed_version': np.array(self.speed_dep_seed_version),
      'centers': np.array(self.speed_bin_centers, dtype=float),
      'lafs': np.array(lafs, dtype=float),
      'frictions': np.array(frictions, dtype=float),
      'decays': np.array(self.speed_bin_decays, dtype=float),
      **{f'points_{i}': np.asarray(bucket.get_points(), dtype=float).reshape(-1, 3)[:, [0, 2]] for i, bucket in enumerate(self.speed_bin_points)},
    }

  def write_speed_bins_cache(self, snapshot):
    """Writes a snapshot atomically, so a power cut never leaves half a file."""
    if snapshot is None:
      return
    tmp_path = self.speed_bins_cache_path + ".tmp.npz"
    try:
      with open(tmp_path, 'wb') as f:
        np.savez(f, **snapshot)
        f.flush()
        os.fsync(f.fileno())
      os.replace(tmp_path, self.speed_bins_cache_path)
    except OSError:
      cloudlog.exception("speed-dep: failed to write bin cache")
