"""The StarPilot choice on a Mazda behind the steer-to-zero EPS envelope is the ZoomPilot speed-bin controller (by Zeph Leggett)."""
import json

import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.fingerprints import FW_VERSIONS
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.controls.lib.latcontrol_torque import INTERP_SPEEDS, KP_INTERP, LatControlTorque
from openpilot.starpilot.lateral.controller_selection import (
  ControllerMode, default_selection, policy_for, replace_mode, selection_from_bytes, speed_bin_controller, speed_bins_selected,
)
from openpilot.starpilot.lateral.mazda_speed_bin_policy import MazdaSpeedBinTorquePolicy
from openpilot.starpilot.lateral.torque_extension import selected_policy
from openpilot.starpilot.ui.controller_feature import CHOICES, MODES, SPEED_BIN_CHOICES, controller_choices

Ecu = structs.CarParams.Ecu
CX5_2022_EPS = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
CX5_2017_EPS = FW_VERSIONS[CAR.MAZDA_CX5][(Ecu.eps, 0x730, None)][0]


def _cp(car=CAR.MAZDA_3_2014, eps=CX5_2022_EPS):
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
  return CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False)


def test_envelope_mazda_offers_the_speed_bin_controller():
  cp = _cp()
  assert policy_for(cp) == 'generic'  # unchanged, so saved FLM state keyed on the policy stays put
  assert speed_bin_controller(cp)
  assert default_selection(cp).mode == ControllerMode.STARPILOT
  assert controller_choices(cp) == SPEED_BIN_CHOICES


@pytest.mark.parametrize('car,eps', [(CAR.MAZDA_3_2014, CX5_2017_EPS), (CAR.MAZDA_CX5_2022, CX5_2022_EPS)])
def test_other_mazdas_keep_the_generic_controller(car, eps):
  cp = _cp(car, eps)
  assert not speed_bin_controller(cp)
  # upstream's default controller for them, whatever it is, never runs the speed bins
  assert not speed_bins_selected(cp, default_selection(cp))
  assert controller_choices(cp) == CHOICES


def test_selected_by_default_unless_stock_is_saved():
  cp = _cp()
  assert speed_bins_selected(cp, selection_from_bytes(cp, None))
  assert not speed_bins_selected(cp, selection_from_bytes(cp, replace_mode(None, cp, ControllerMode.STANDARD)))
  assert speed_bins_selected(cp, selection_from_bytes(cp, replace_mode(None, cp, ControllerMode.STARPILOT)))
  # an unreadable document keeps the default, and controlsd agrees with the steering controller on it
  bad = json.dumps({'version': 1, 'vehicles': {str(cp.carFingerprint): {'brand': 'mazda', 'mode': 'zoom'}}}).encode()
  invalid = selection_from_bytes(cp, bad)
  assert invalid.source == 'invalid' and invalid.mode == ControllerMode.STARPILOT
  assert speed_bins_selected(cp, invalid)


def test_both_labels_map_to_the_saved_modes():
  assert MODES['ZoomPilot Controller'] == MODES['StarPilot Controller'] == ControllerMode.STARPILOT
  assert MODES['Stock Controller'] == ControllerMode.STANDARD


def test_controller_runs_upstream_law_and_gains():
  cp = _cp().as_reader()  # controlsd hands the controller a reader
  ci = CarInterface(cp)
  zoom = LatControlTorque(cp, ci, DT_CTRL, controller_mode=ControllerMode.STARPILOT)
  assert isinstance(selected_policy(zoom), MazdaSpeedBinTorquePolicy)
  assert zoom.starpilot_extension.parameter_factor is None
  assert [list(row) for row in zoom.pid._k_p] == [list(INTERP_SPEEDS), list(KP_INTERP)]

  standard = LatControlTorque(cp, ci, DT_CTRL, controller_mode=ControllerMode.STANDARD)
  assert standard.starpilot_extension is None


def test_off_envelope_starpilot_choice_stays_the_generic_policy():
  from openpilot.starpilot.lateral.generic_torque_policy import GenericTorquePolicy
  # the stock-AOL CX-5 2022 steers on the 800-count envelope; every other Mazda without the envelope is dashcam-only
  cp = _cp(CAR.MAZDA_CX5_2022).as_reader()
  controller = LatControlTorque(cp, CarInterface(cp), DT_CTRL, controller_mode=ControllerMode.STARPILOT)
  assert isinstance(selected_policy(controller), GenericTorquePolicy)


@pytest.mark.parametrize('field', ['factor', 'friction'])
@pytest.mark.parametrize('mode', [ControllerMode.STARPILOT, ControllerMode.STANDARD])
def test_one_custom_value_keeps_the_other_learned_at_every_speed(tmp_path, monkeypatch, field, mode):
  from pathlib import Path
  from types import SimpleNamespace
  from openpilot.common.params import Params
  from openpilot.selfdrive.locationd import speed_bin_learner, torqued
  from openpilot.starpilot.lateral.controller_selection import DOCUMENT_KEY as SELECTION_KEY
  from openpilot.starpilot.lateral.torque_runtime import TorqueHost, runtime_enabled
  from openpilot.starpilot.lateral.torque_settings import DOCUMENT_KEY, replace_field, serialize_document
  monkeypatch.setattr(speed_bin_learner, 'SPEED_BINS_CACHE_PATH', str(tmp_path / 'bins.npz'))
  params, cp = Params(str(tmp_path)), _cp()
  tune = cp.lateralTuning.torque
  basis = (float(tune.latAccelFactor), float(tune.latAccelOffset), float(tune.friction))
  custom = basis[0 if field == 'factor' else 2] * 1.1
  Path(params.get_param_path(SELECTION_KEY)).write_bytes(replace_mode(None, cp, mode))
  Path(params.get_param_path(DOCUMENT_KEY)).write_bytes(
    serialize_document(replace_field({}, str(cp.carFingerprint), basis, field, 'custom', custom)))
  assert runtime_enabled(cp, params)
  speed_bins = mode == ControllerMode.STARPILOT
  estimator = torqued.TorqueEstimator(cp, allow_learning=True, speed_bins=speed_bins)
  host = TorqueHost(params, cp, allow_learning=True)
  now = 20_000_000_000
  for v_ego in (3., 7., 12., 18., 25., 33., 38.):
    published = estimator.apply_speed_bins(estimator.get_msg(), v_ego).lateralTorqueParameters
    assert published.useParams == speed_bins and not published.valid
    class Messages(SimpleNamespace):
      def __getitem__(self, name, published=published):
        return published
    now += 10_000_000
    name = 'lateralTorqueParameters'
    host.sample(Messages(all_checks=lambda _: True, logMonoTime={name: now}, recv_time={name: now / 1e9}), now_ns=now, lat_active=True)
    learned = (published.latAccelFactorFiltered, published.frictionCoefficientFiltered) if speed_bins else (basis[0], basis[2])
    expected = (custom, learned[1]) if field == 'factor' else (learned[0], custom)
    assert (host.selected.lat_accel_factor, host.selected.friction) == pytest.approx(expected)
