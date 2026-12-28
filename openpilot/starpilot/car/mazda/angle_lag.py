"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

From ZoomPilot by Zeph Leggett (sunnypilot/livedelay firmware_lag.py and lag_cache.py), made smaller for SoulPilot.

The steering delay of the EPS firmware on the car, for lagd. An angle EPS's delay depends on the law its firmware runs, and one
fingerprint covers them all: CarParams.steerActuatorDelay is the longest, and the car side reports the firmware's own once the EPS
has named it (StarPilotCarState.angleEps). lagd then starts from that delay, and an estimate learnt on one firmware is never
restored on another. The delay a firmware is told with is part of what an estimate was learnt under: the model plans with it. So
the tag carries it, and lagd starts again when it changes.

An angle EPS also switches between torque and angle steering on one fingerprint, and the two are different plants: steering by angle
has its own cache, and steering by torque keeps lagd's own, which nothing here touches.
"""
from openpilot.cereal import log
from openpilot.common.swaglog import cloudlog
from opendbc.car.structs import car
from openpilot.starpilot.schema_cache import get_cache, put_cache

ANGLE_KEY = "LiveDelayAngle"
FIRMWARE_KEY = "LiveDelayAngleFirmware"


def lag_cache_key(CP) -> str:
  angle = CP is not None and CP.brand == 'mazda' and CP.steerControlType == car.CarParams.SteerControlType.angle
  return ANGLE_KEY if angle else "LiveDelay"


def firmware_tag(CP, build: int, cal_id: int, delay: float) -> str:
  return f"{CP.carFingerprint}:{build:02x}:{cal_id:04x}:{round(delay * 1000)}"


class AngleLag:
  """lagd's cache on a Mazda that steers by angle: the CarParams delay until the EPS has named its firmware, within its first second."""
  def __init__(self, params, CP, retrieve):
    """retrieve: lagd's own reader of a cached message, given its bytes"""
    self.params, self.CP, self.retrieve = params, CP, retrieve
    self.tag: str | None = None

  def update(self, angle_eps, learner) -> None:
    delay = float(angle_eps.steerActuatorDelay)
    if delay <= 0.0:
      return
    tag = firmware_tag(self.CP, angle_eps.firmwareBuild, angle_eps.firmwareCalId, delay)
    if tag == self.tag:
      return
    self.tag = tag
    restored = None
    if self.params.get(FIRMWARE_KEY) == tag and (data := get_cache(self.params, ANGLE_KEY)) is not None:
      try:
        with log.Event.from_bytes(data) as msg:
          restored = self.retrieve(msg.lateralDelay)
      except Exception as e:
        cloudlog.error(f"Failed to retrieve initial lag: {e}")
    cloudlog.event("lagd firmware", firmware=tag, steer_actuator_delay=delay, car_params_delay=self.CP.steerActuatorDelay, restored=restored)
    learner.set_steer_actuator_delay(delay, restored)

  def write(self, msg) -> None:
    """A drive that never saw the firmware writes nothing"""
    if self.tag is not None:
      put_cache(self.params, ANGLE_KEY, msg)
      self.params.put(FIRMWARE_KEY, self.tag)
