"""
Lets ZoomPilot's angle EPS tests by Zeph Leggett run on SoulPilot's port as they are written: ZoomPilot has its own event list
(events_zp.py) and message (carStateSP), SoulPilot hands Alerts to selfdrived's alert manager and refuses an engagement with one
upstream event (angle_eps_events.py).
"""
from types import SimpleNamespace

from openpilot.cereal import messaging
from openpilot.selfdrive.selfdrived.events import ET, Events as UpstreamEvents
from openpilot.starpilot.car.mazda import angle_eps_events as E


class _Names:
  def __getattr__(self, name):
    assert name in E.ALERTS, name
    return name


EventNameZP = _Names()
EVENTS_ZP = {name: {ET.WARNING if kind == E.STEERING_WARNING else kind: alert for kind, alert in kinds.items()} |
             ({ET.NO_ENTRY: None} if name in ("angleEpsUnaskedTorqueRestart",) else {}) for name, kinds in E.ALERTS.items()}


class Events(UpstreamEvents):
  def has(self, event):
    return event in self.names

  @classmethod
  def of(cls, events):
    got = cls()
    for name in events.names:
      got.add(name)
    return got


def car_state_sp():
  msg = messaging.new_message('starpilotCarState').starpilotCarState
  return SimpleNamespace(zoompilot=SimpleNamespace(angleEps=msg.angleEps))


class Told:
  def __init__(self, names, refused):
    self.names, self.refused = names, refused

  def has(self, name):
    return name in self.names

  def contains(self, kind):
    return (kind == ET.NO_ENTRY and self.refused) or any(kind in EVENTS_ZP[n] for n in self.names)

  def create_alerts(self, kinds, _args=None):
    return [a for n in self.names for k, a in EVENTS_ZP[n].items() if k in kinds and a is not None]


class CarSpecificEventsSP:
  """car_specific.py's shape over AngleEpsEvents. The refusal is taken out of upstream's events, where ZoomPilot has none."""
  def __init__(self, CP, _CP_SP=None, params=None):
    self.CP, self.real = CP, E.AngleEpsEvents(CP, params or SimpleNamespace(get_bool=lambda _: False))

  def update(self, CS, events, cs_sp, steering=True):
    self.real.angle = E.angle_steering(self.CP)
    self.real.update(CS, cs_sp.zoompilot.angleEps, events, steering=steering)
    refused = E.REFUSE_EVENT in events.names
    E.remove(events, E.REFUSE_EVENT)
    told = Told(list(self.real.names), refused)
    return SimpleNamespace(zp=told, names=[], contains=told.contains, create_alerts=told.create_alerts)


def EngagementEvents(_events, events_sp):
  return events_sp
