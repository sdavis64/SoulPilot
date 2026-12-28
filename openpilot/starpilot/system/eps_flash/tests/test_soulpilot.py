"""What SoulPilot does differently from ZoomPilot around its flasher: the comma 3's battery reading, and what waits for a flash."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.prefix import OpenpilotPrefix
from openpilot.starpilot.system.eps_flash import epsflashd, page
from openpilot.starpilot.system.eps_flash.tests.test_eps_flash import OK_PANDA, FakeSM, daemon

Panda = log.PandaState.PandaType


class Comma3SM(FakeSM):
  """A comma 3's: the panda says 200 mV, the comma's own sensor the truth."""
  def __init__(self, panda_type=Panda.dos, som_mv=13400, new=True, **kw):
    super().__init__(**kw)
    self.panda_type, self.som_mv = panda_type, som_mv
    self.updated["peripheralState"] = new

  def __getitem__(self, k):
    if k == "peripheralState":
      return SimpleNamespace(voltage=self.som_mv)
    got = super().__getitem__(k)
    if k == "pandaStates":
      got[0].pandaType = self.panda_type
    return got


@pytest.mark.parametrize("sm,want", [
  ({"panda": {**OK_PANDA, "voltage": 200}}, 13400),
  ({"panda": {**OK_PANDA, "voltage": 200}, "som_mv": 200}, 200),               # the sensor was not read yet: far too low, nothing starts
  ({"panda": {**OK_PANDA, "voltage": 200}, "new": False}, None),               # nothing new: the last reading ages
  ({"panda": {**OK_PANDA, "voltage": 12600}, "panda_type": Panda.tres}, 12600),  # a comma 3X, as in ZoomPilot
])
def test_the_battery_reading(tmp_path, monkeypatch, sm, want):
  d, _ = daemon(tmp_path, monkeypatch)
  d.sm = Comma3SM(**sm)
  assert d.battery_mv() == want


def test_no_panda_no_reading(tmp_path, monkeypatch):
  d, _ = daemon(tmp_path, monkeypatch)
  d.sm = Comma3SM()
  monkeypatch.setattr(d, "panda", lambda: None)
  assert d.battery_mv() is None


@pytest.mark.parametrize("som_mv,opens", [(13400, True), (11000, False)])
def test_the_gate_reads_the_comma_3s_own_sensor(tmp_path, monkeypatch, som_mv, opens):
  d, _ = daemon(tmp_path, monkeypatch)
  d.sm = Comma3SM(panda={**OK_PANDA, "voltage": 200}, som_mv=som_mv)
  for _ in range(3):
    d.step()
  st = d.snapshot()
  assert st["battery_v"] == som_mv / 1000
  assert any("battery" in g for g in st["gates_backup"]) != opens


def test_the_daemon_listens_to_the_comma_3s_sensor():
  import inspect
  assert '"peripheralState"' in inspect.getsource(epsflashd)


@pytest.fixture
def params():
  with OpenpilotPrefix():      # its own settings: these tests also run beside each other
    yield Params()


@pytest.mark.parametrize("what", ["DoReboot", "DoShutdown", "DoUninstall", "save me"])
def test_the_manager_waits_for_a_flash(params, monkeypatch, tmp_path, what):
  from openpilot.system.manager import manager
  ticks = []

  class SM(dict):
    def update(self, _):
      ticks.append(1)
      if len(ticks) == 4:
        params.put_bool("EpsFlashSession", False, block=True)
      assert len(ticks) < 9, "it never ended"
    def all_checks(self, _):
      return False
  sm = SM(deviceState=SimpleNamespace(started=False), pandaStates=[], carParams=None)
  monkeypatch.setattr(manager, "messaging", SimpleNamespace(SubMaster=lambda *a, **k: sm, PubMaster=lambda *a: MagicMock(),
                                                            new_message=lambda *a, **k: MagicMock()))
  monkeypatch.setattr(manager, "managed_processes", {"modeld": MagicMock(proc=None)})
  monkeypatch.setattr(manager, "ensure_running", lambda *a, **k: None)
  monkeypatch.setattr(manager, "clear_bookmark_checkpoint", lambda: None)
  taken = []
  request = tmp_path / "request"
  monkeypatch.setattr(manager.save_me, "REQUEST", request)
  monkeypatch.setattr(manager.save_me, "available", lambda: True)
  monkeypatch.setattr(manager, "PhysicalSource", lambda _: MagicMock())
  monkeypatch.setattr(manager.save_me, "take_request", lambda **k: taken.append(len(ticks)) or True)
  if what == "save me":
    request.touch()
  else:
    params.put_bool(what, True, block=True)
  params.put_bool("EpsFlashSession", True, block=True)
  result = manager.manager_thread()
  assert len(ticks) == 4, "not before the session ended, and at once after it"
  assert (taken, result) == (([4], True) if what == "save me" else ([], False))


def test_the_updater_restarts_nothing_under_a_page_or_a_flash(params):
  import time
  from openpilot.system.updated import updated
  asked = []

  class P:
    def __init__(self, held):
      self.held = held
    def get(self, k, *a, **kw):
      if k == "UpdaterFastState":
        asked.append(1)
        return {}
      return params.get(k)
    def get_bool(self, k):
      return self.held == k or params.get_bool(k)
  assert updated.Updater.maybe_restart(SimpleNamespace(params=P("EpsFlashSession"))) is False and asked == []
  params.put("EpsFlashPage", time.monotonic(), block=True)
  assert page.offroad_page_holds(params, time.monotonic())
  assert updated.Updater.maybe_restart(SimpleNamespace(params=P(None))) is False and asked == []
  params.remove("EpsFlashPage")
  assert not page.offroad_page_holds(params, time.monotonic())
  updated.Updater.maybe_restart(SimpleNamespace(params=P(None)))
  assert asked == [1], "the ordinary way again"


def test_the_flasher_knows_the_car_that_card_saved(params, tmp_path):
  """The first try in my car: Back Up stayed grey, because the flasher read the saved car as ZoomPilot's plain bytes."""
  from opendbc.car.structs import car
  from openpilot.starpilot.schema_cache import put_cache
  from openpilot.starpilot.system.eps_flash import session, view
  d = epsflashd.Daemon(params=params, sm=FakeSM(), transport_factory=MagicMock(), store_root=str(tmp_path), patch_dirs=())
  about_the_car = ("car not read", "not a Mazda")

  def blocked():
    return [g for g in d.gates(session.VOLTAGE_BACKUP_MV) if g.startswith(about_the_car)]
  assert len(blocked()) == 2 and d.brand() is None
  vin = "JM1TEST0000000001"
  put_cache(params, "CarParamsPersistent", car.CarParams.new_message(brand="mazda", carFingerprint="MAZDA_3_2014", carVin=vin), block=True)
  assert blocked() == [] and d.brand() == "mazda", "saved while the flasher runs"
  assert d.vin() == vin and d.store().unit_dir.endswith(vin)
  st = {"state": "done", "action": "identify", "identity": {"where": "app", "f188": view.STOCK_F188, "modified": False},
        "offers": {"backup": True}, "gates_backup": blocked()}
  assert view.buttons(st) == [("backup", True)]
  put_cache(params, "CarParamsPersistent", car.CarParams.new_message(brand="toyota", carVin=vin), block=True)
  assert blocked() == ["not a Mazda (CarParamsPersistent)"]
  params.put("CarParamsPersistent", b"not a saved car", block=True)
  assert len(blocked()) == 2
