"""Estimator references stay scoped, truthful and separate from saved edits."""
from dataclasses import replace
from types import SimpleNamespace
import json

import pytest
from opendbc.car.car_helpers import interfaces
from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.selfdrive.locationd import speed_bin_learner, torqued
from openpilot.starpilot.schema_cache import put_cache
from openpilot.starpilot.ui.feature_settings_owner import FeatureSettingsOwner
from openpilot.starpilot.ui.feature_settings_state import FeatureSettingsRequest, row_default
from openpilot.starpilot.ui.learned_steering import learned_references

NOW = 100_000_000_000


class Messages(SimpleNamespace):
  def __getitem__(self, name):
    return self.data[name]


def estimator_messages(cp):
  events = {}
  for service in ('lateralDelay', 'lateralTorqueParameters', 'vehicleParameters'):
    event = log.Event.new_message(valid=True, logMonoTime=NOW - 100_000_000)
    event.init(service)
    events[service] = event
  events['lateralDelay'].lateralDelay = {
    'version': 1, 'status': 'estimated', 'validBlocks': 10, 'lateralDelay': .34,
    'lateralDelayEstimate': .347, 'lateralDelayEstimateStd': .01, 'calPerc': 100}
  events['lateralTorqueParameters'].lateralTorqueParameters = {
    'version': torqued.VERSION, 'valid': True, 'useParams': True, 'totalBucketPoints': 1000,
    'latAccelFactorFiltered': cp.lateralTuning.torque.latAccelFactor * .9,
    'frictionCoefficientFiltered': cp.lateralTuning.torque.friction * 17 / 18, 'calPerc': 100}
  events['vehicleParameters'].vehicleParameters = {
    'valid': True, 'sensorValid': True, 'posenetValid': True, 'steerRatioValid': True, 'steerRatio': cp.steerRatio + .5}
  return events


def setup_sources(tmp_path, *, live=True):
  cp = interfaces['HYUNDAI_IONIQ_6'].get_non_essential_params('HYUNDAI_IONIQ_6')
  params = Params(str(tmp_path))
  events = estimator_messages(cp)
  put_cache(params, 'CarParamsPrevRoute', cp, block=True)
  for key, service in (('LiveDelay', 'lateralDelay'), ('LiveTorqueParameters', 'lateralTorqueParameters'),
                       ('LiveParametersV2', 'vehicleParameters')):
    put_cache(params, key, events[service], block=True)
  data = {service: getattr(event, service) for service, event in events.items()}
  data.update(carParams=cp, deviceState=SimpleNamespace(started=True))
  sm = Messages(data=data, seen=dict.fromkeys(data, True), alive=dict.fromkeys(data, True), valid=dict.fromkeys(data, True),
                logMonoTime=dict.fromkeys(data, NOW - 100_000_000), recv_time=dict.fromkeys(data, (NOW - 50_000_000) / 1e9))
  owner = FeatureSettingsOwner(params, lambda _: True, vehicle_fingerprint=lambda: cp.carFingerprint, vehicle_params=lambda: cp,
                               learning_messages=lambda: sm if live else None)
  return cp, params, owner, sm, events


def test_live_estimates_do_not_replace_manual_or_default_values(tmp_path):
  cp, params, owner, sm, _ = setup_sources(tmp_path)
  from openpilot.starpilot.lateral.delay_preferences import KEY, replace_delay
  params.put(KEY, json.loads(replace_delay(None, cp, .61)), block=True)
  sm.data['lateralDelay'].lateralDelay = .61  # The applied manual projection retains the unmodified estimate.
  references = learned_references(owner, now_ns=NOW)
  assert references['steering_delay'] == 'Live learned · 0.347 s'
  assert references['torque:factor:value'] == 'Live learned · 2.700'
  assert references['torque:friction:value'] == 'Live learned · 0.085'
  assert references['torque:ratio:value'] == f'Live learned · {cp.steerRatio + .5:.2f}'
  row = next(row for row in owner.snapshot('torque/developer', parked=True, system_long=False,
             lateral_context=True, metric=False).rows if row.key == 'steering_delay')
  assert row.value == '0.61' and row.default_value == 'Automatic'
  assert row_default(row) is not None


@pytest.mark.parametrize('condition', ['offroad', 'old_stamp', 'old_receipt', 'invalid', 'dead', 'future', 'wrong_live_car'])
def test_unusable_live_sources_fall_back_to_explicit_last_learned(tmp_path, condition):
  cp, _, owner, sm, _ = setup_sources(tmp_path)
  if condition == 'offroad':
    sm.data['deviceState'].started = False
  elif condition == 'wrong_live_car':
    other = cp.as_reader().as_builder()
    other.carVin = 'OTHER_CAR'
    sm.data['carParams'] = other
  elif condition == 'old_stamp':
    sm.logMonoTime['lateralDelay'] = NOW - 3_000_000_000
  elif condition == 'old_receipt':
    sm.recv_time['lateralDelay'] = (NOW - 3_000_000_000) / 1e9
  elif condition == 'future':
    sm.logMonoTime['lateralDelay'] = NOW + 1
  else:
    getattr(sm, 'valid' if condition == 'invalid' else 'alive')['lateralDelay'] = False
  assert learned_references(owner, now_ns=NOW)['steering_delay'] == 'Last learned · 0.347 s'


@pytest.mark.parametrize('change', ['vehicle', 'controller', 'tune', 'delay', 'ratio', 'vin'])
def test_persisted_values_require_matching_vehicle_and_controller_basis(tmp_path, change):
  cp, _, owner, _, _ = setup_sources(tmp_path, live=False)
  if change == 'vehicle':
    cp.carFingerprint = 'KIA_EV6'
  elif change == 'controller':
    cp.lateralTuning.init('pid')
  elif change == 'tune':
    cp.lateralTuning.torque.latAccelFactor += .1
  elif change == 'delay':
    cp.steerActuatorDelay += .1
  elif change == 'ratio':
    cp.steerRatio += .1
  else:
    cp.carVin = 'OTHER_CAR'
  assert learned_references(owner, now_ns=NOW) == {}


@pytest.mark.parametrize('condition', ['unestimated', 'invalid', 'version', 'blocks', 'std', 'nan'])
def test_default_or_invalid_delay_is_not_labelled_learned(tmp_path, condition):
  _, params, owner, _, events = setup_sources(tmp_path, live=False)
  message = events['lateralDelay'].lateralDelay
  if condition in ('unestimated', 'invalid'):
    message.status = condition
  else:
    setattr(message, {'version': 'version', 'blocks': 'validBlocks', 'std': 'lateralDelayEstimateStd',
                     'nan': 'lateralDelayEstimate'}[condition], {'version': 2, 'blocks': 0, 'std': .2, 'nan': float('nan')}[condition])
  put_cache(params, 'LiveDelay', events['lateralDelay'], block=True)
  references = learned_references(owner, now_ns=NOW)
  assert 'steering_delay' not in references
  assert references['torque:factor:value'].startswith('Last learned')


def test_one_broken_cache_does_not_hide_other_estimates_or_modify_data(tmp_path):
  _, params, owner, _, _ = setup_sources(tmp_path, live=False)
  params.put('LiveDelay', b'broken cache', block=True)
  before = params.get('LiveDelay')
  references = learned_references(owner, now_ns=NOW)
  assert 'steering_delay' not in references
  assert references['torque:friction:value'] == 'Last learned · 0.085'
  assert params.get('LiveDelay') == before


def test_reference_refresh_is_not_a_setting_change_or_write_dependency(tmp_path):
  _, _, owner, _, _ = setup_sources(tmp_path, live=False)
  row = next(row for row in owner.snapshot('torque/developer', parked=True, system_long=False,
             lateral_context=True, metric=False).rows if row.key == 'steering_delay')
  refreshed = replace(row, learned_value='Live learned · 0.355 s')
  assert row == refreshed and repr(row) == repr(refreshed)
  request = FeatureSettingsRequest(row.key, row.source, '.62', vehicle_fingerprint=row.vehicle_fingerprint,
                                   capability=row.capability, dependencies=row.dependencies)
  assert owner.apply(request)


def test_fresh_collecting_progress_is_shown_without_inventing_a_learned_value(tmp_path):
  _, params, owner, sm, _ = setup_sources(tmp_path)
  params.remove('LiveDelay')
  params.remove('LiveTorqueParameters')
  sm.data['lateralTorqueParameters'].valid = False
  sm.data['lateralTorqueParameters'].calPerc = 14
  sm.data['lateralDelay'].status = 'unestimated'
  sm.data['lateralDelay'].calPerc = 22
  refs = learned_references(owner, now_ns=NOW)
  assert refs['torque:factor:value'] == refs['torque:friction:value'] == 'Learning · 14%'
  assert refs['steering_delay'] == 'Learning · 22%'


def test_current_progress_is_appended_to_historical_values_only_when_fresh(tmp_path):
  _, _, owner, sm, _ = setup_sources(tmp_path)
  sm.data['lateralTorqueParameters'].valid = False
  sm.data['lateralTorqueParameters'].calPerc = 14
  sm.data['lateralDelay'].status = 'unestimated'
  sm.data['lateralDelay'].calPerc = 22
  refs = learned_references(owner, now_ns=NOW)
  assert refs['torque:factor:value'] == 'Last learned · 2.700 · 14%'
  assert refs['torque:friction:value'] == 'Last learned · 0.085 · 14%'
  assert refs['steering_delay'] == 'Last learned · 0.347 s · 22%'
  sm.logMonoTime['lateralDelay'] = NOW - 3_000_000_000
  assert learned_references(owner, now_ns=NOW)['steering_delay'] == 'Last learned · 0.347 s'


@pytest.mark.parametrize('percent', [0, 50, 99])
def test_partial_live_estimate_keeps_its_value_and_adds_progress(tmp_path, percent):
  _, _, owner, sm, _ = setup_sources(tmp_path)
  sm.data['lateralTorqueParameters'].calPerc = percent
  sm.data['lateralDelay'].calPerc = percent
  refs = learned_references(owner, now_ns=NOW)
  assert refs['torque:factor:value'] == f'Live learned · 2.700 · {percent}%'
  assert refs['torque:friction:value'] == f'Live learned · 0.085 · {percent}%'
  assert refs['steering_delay'] == f'Live learned · 0.347 s · {percent}%'


@pytest.mark.parametrize('condition', ['disabled', 'bad_percent', 'wrong_version', 'wrong_car', 'offroad'])
def test_progress_requires_current_qualified_estimator_identity(tmp_path, condition):
  cp, _, owner, sm, _ = setup_sources(tmp_path)
  torque = sm.data['lateralTorqueParameters']
  torque.calPerc = 14
  if condition == 'disabled':
    torque.useParams = False
  elif condition == 'bad_percent':
    torque.calPerc = 101
  elif condition == 'wrong_version':
    torque.version = torqued.VERSION + 1
  elif condition == 'wrong_car':
    other = cp.as_reader().as_builder()
    other.carVin = 'OTHER'
    sm.data['carParams'] = other
  else:
    sm.data['deviceState'].started = False
  assert '14%' not in learned_references(owner, now_ns=NOW).get('torque:factor:value', '')


def test_device_rows_and_galaxy_projection_share_current_progress(tmp_path, monkeypatch):
  from openpilot.starpilot.galaxy.settings import _projection
  _, _, owner, sm, _ = setup_sources(tmp_path)
  sm.data['lateralTorqueParameters'].valid = False
  sm.data['lateralTorqueParameters'].calPerc = 14
  sm.data['lateralDelay'].status = 'unestimated'
  sm.data['lateralDelay'].calPerc = 22
  monkeypatch.setattr('openpilot.starpilot.ui.learned_steering.time.monotonic_ns', lambda: NOW)
  rows = owner.snapshot('torque/developer', parked=True, system_long=False, lateral_context=True, metric=False).rows
  expected = {'steering_delay': '22%', 'torque:factor:value': '14%', 'torque:friction:value': '14%'}
  found = {row.key: row for row in rows if row.key in expected}
  assert found.keys() == expected.keys()
  for key, suffix in expected.items():
    assert found[key].learned_value.endswith(suffix)
    assert _projection(found[key])['learnedValue'] == found[key].learned_value


MAZDA_EPS = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
LEARNED_BIN = 5  # 18.7 to 24.5 m/s


def zoompilot_sources(tmp_path, monkeypatch, *, learned=True, live=True):
  """A Mazda3 on the ZoomPilot controller whose torqued has fitted one speed range and part filled the one below it."""
  from opendbc.car import gen_empty_fingerprint, structs
  _, params, _, sm, events = setup_sources(tmp_path)
  fw = [structs.CarParams.CarFw(ecu=structs.CarParams.Ecu.eps, address=0x730, fwVersion=MAZDA_EPS, brand='mazda')]
  cp = interfaces['MAZDA_3_2014'].get_params('MAZDA_3_2014', gen_empty_fingerprint(), fw, False, False, False)
  put_cache(params, 'CarParamsPrevRoute', cp, block=True)
  sm.data['carParams'] = cp
  monkeypatch.setattr(speed_bin_learner, 'SPEED_BINS_CACHE_PATH', str(tmp_path / 'torque_speed_bins.npz'))
  if learned:
    estimator = torqued.TorqueEstimator(cp, allow_learning=True, speed_bins=True)
    for lo, hi in torqued.STEER_BUCKET_BOUNDS:
      for step in range(60):
        steer = lo + (hi - lo) * (step + .5) / 60
        estimator.add_speed_bin_point(steer, 2.4 * steer + (.05 if step % 2 else -.05), 21.)
        if lo > -.5:
          estimator.add_speed_bin_point(steer, 2.4 * steer, 16.4)
    for _ in range(400):
      estimator._speed_bin_dirty[LEARNED_BIN] = True
      estimator.update_speed_bins()
    estimator.write_speed_bins_cache(estimator.speed_bins_snapshot())
  owner = FeatureSettingsOwner(params, lambda _: True, vehicle_fingerprint=lambda: cp.carFingerprint, vehicle_params=lambda: cp,
                               learning_messages=lambda: sm if live else None)
  return cp, params, owner, sm


def developer_rows(owner):
  return owner.snapshot('torque/developer', parked=True, system_long=False, lateral_context=True, metric=False).rows


def test_the_learner_version_torqued_publishes_is_accepted(tmp_path):
  cp, _, owner, sm, _ = setup_sources(tmp_path)
  published = torqued.TorqueEstimator(cp, allow_learning=False).get_msg().lateralTorqueParameters
  assert sm.data['lateralTorqueParameters'].version == published.version
  assert learned_references(owner, now_ns=NOW)['torque:factor:value'] == 'Live learned · 2.700'


def test_zoompilot_shows_every_speed_range(tmp_path, monkeypatch):
  cp, _, owner, _ = zoompilot_sources(tmp_path, monkeypatch, live=False)
  rows = developer_rows(owner)
  start = next(i for i, row in enumerate(rows) if row.label == 'Learned by speed')
  bins = rows[start + 1:]
  assert [row.label for row in bins] == ['4–11 mph', '11–18 mph', '18–24 mph', '24–32 mph', '32–42 mph', '42–55 mph',
                                         '55–70 mph', '70–80 mph', '80–89 mph']
  saved = speed_bin_learner.read_saved_speed_bins(cp)
  assert [b.learned for b in saved] == [i == LEARNED_BIN for i in range(9)]
  assert saved[LEARNED_BIN].factor > 1.99
  assert bins[LEARNED_BIN].value == f'Lat Accel {saved[LEARNED_BIN].factor:.3f} · Friction {saved[LEARNED_BIN].friction:.3f}'
  assert bins[LEARNED_BIN].reason == 'Learned · started at 1.990 · 0.110'
  assert bins[4].value == 'Lat Accel 1.940 · Friction 0.135'
  assert bins[4].reason == 'Starting values · learning 50%'  # one steering group is still empty
  assert bins[0].reason == 'Starting values · learning 0%'
  assert not any(row.key or row.available for row in rows[start:])


def test_zoompilot_progress_matches_the_learner(tmp_path, monkeypatch):
  cp, _, _, _ = zoompilot_sources(tmp_path, monkeypatch)
  estimator = torqued.TorqueEstimator(cp, allow_learning=True, speed_bins=True)
  assert [b.percent for b in speed_bin_learner.read_saved_speed_bins(cp)] == [b.get_valid_percent() for b in estimator.speed_bin_points]
  assert [(b.factor, b.friction) for b in speed_bin_learner.read_saved_speed_bins(cp)] == list(zip(*estimator.speed_bin_values(), strict=True))


def test_zoompilot_rows_never_show_the_whole_car_fit(tmp_path, monkeypatch):
  _, _, owner, sm = zoompilot_sources(tmp_path, monkeypatch)
  torque = sm.data['lateralTorqueParameters']
  torque.valid = False  # the whole-car fit isn't ready, the speed ranges are
  torque.latAccelFactorFiltered, torque.frictionCoefficientFiltered = 2.213, .1044
  refs = learned_references(owner, now_ns=NOW)
  assert refs['torque:factor:value'] == 'At this speed · 2.213'
  assert refs['torque:friction:value'] == 'At this speed · 0.104'
  sm.data['deviceState'].started = False
  refs = learned_references(owner, now_ns=NOW)
  assert refs['torque:factor:value'] == refs['torque:friction:value'] == 'Learned by speed · see below'


@pytest.mark.parametrize('damage', ['missing', 'garbage', 'other_car', 'out_of_range'])
def test_unusable_speed_ranges_show_the_starting_values(tmp_path, monkeypatch, damage):
  import numpy as np
  cp, _, owner, _ = zoompilot_sources(tmp_path, monkeypatch, learned=damage != 'missing')
  path = tmp_path / 'torque_speed_bins.npz'
  if damage == 'garbage':
    path.write_bytes(path.read_bytes()[:900])
  elif damage in ('other_car', 'out_of_range'):
    with np.load(path) as cache:
      saved = dict(cache)
    if damage == 'other_car':
      saved['restore_key'] = np.array('someone else')
    else:
      saved['lafs'][LEARNED_BIN] = 9.
    np.savez(path, **saved)
  bins = speed_bin_learner.read_saved_speed_bins(cp)
  assert len(bins) == 9 and not any(b.learned for b in bins)
  assert all((b.factor, b.friction) == (b.seed_factor, b.seed_friction) for b in bins)
  assert any(row.label == 'Learned by speed' for row in developer_rows(owner))


def test_speed_ranges_only_show_while_zoompilot_steers(tmp_path, monkeypatch):
  from openpilot.starpilot.lateral.controller_selection import DOCUMENT_KEY, ControllerMode, replace_mode
  cp, params, owner, _ = zoompilot_sources(tmp_path, monkeypatch)
  params.put(DOCUMENT_KEY, json.loads(replace_mode(None, cp, ControllerMode.STANDARD)), block=True)
  assert not any(row.label == 'Learned by speed' for row in developer_rows(owner))
  _, _, other, _, _ = setup_sources(tmp_path / 'other')
  assert not any(row.label == 'Learned by speed' for row in developer_rows(other))


def test_custom_values_keep_their_own_explanation(tmp_path, monkeypatch):
  _, _, owner, _ = zoompilot_sources(tmp_path, monkeypatch)
  row = next(row for row in developer_rows(owner) if row.key == 'torque:factor:value')
  assert row.reason == 'ZoomPilot uses the values by speed below; a custom value replaces them'
  from openpilot.starpilot.ui.feature_settings_state import row_change
  request = row_change(row, 1)
  assert request is not None and owner.apply(request)
  reasons = {row.key: row.reason for row in developer_rows(owner)}
  assert reasons['torque:factor:value'] == 'Uses your custom value'
  assert reasons['torque:friction:value'] == 'ZoomPilot uses the values by speed below; a custom value replaces them'


def test_metric_speed_ranges(tmp_path, monkeypatch):
  _, params, owner, _ = zoompilot_sources(tmp_path, monkeypatch)
  params.put_bool('IsMetric', True, block=True)
  assert '67–88 km/h' in [row.label for row in developer_rows(owner)]
