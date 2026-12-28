from dataclasses import dataclass, field
from enum import Enum, IntFlag
from functools import cache

import numpy as np

from opendbc.car import Bus, CarSpecs, DbcDict, DT_CTRL, PlatformConfig, Platforms
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.structs import CarParams
from opendbc.car.docs_definitions import CarFootnote, CarHarness, CarDocs, CarParts, Column
from opendbc.car.fw_query_definitions import FwQueryConfig, Request, StdQueries
from opendbc.car.mazda.eps_model import PLATEAU_REQUEST, SLEW_COUNTS_PER_S, ceiling_lookup, flat_span, small_signal_gain

Ecu = CarParams.Ecu


# Steer torque limits

class CarControllerParams:
  STEER_MAX = 800                # theoretical max_steer 2047
  STEER_DELTA_UP = 10             # torque increase per refresh
  STEER_DELTA_DOWN = 25           # torque decrease per refresh
  STEER_DRIVER_ALLOWANCE = 15     # allowed driver torque before start limiting
  STEER_DRIVER_MULTIPLIER = 1     # weight driver torque
  STEER_DRIVER_FACTOR = 1         # from dbc
  STEER_STEP = 1  # 100 Hz

  # The steer-to-zero EPS, ported from ZoomPilot by Zeph Leggett (docs/zoompilot/mazda-lateral.md, 2026-12-06). The controller
  # commands delivered torque through the EPS firmware model (eps_model.py): actuators.torque x EPS_DELIVERED_MAX
  # is the LKAS_EFFECTIVE it wants, and the carcontroller inverts the EPS's map into the 0x243 request.
  EPS_DELIVERED_MAX = 1200        # delivered counts per unit torque: the scale every tune is on
  # The request envelope, mazda.h's MAZDA_EPS_HW_STEERING_LIMITS; the panda safety tests read these.
  EPS_STEER_MAX = PLATEAU_REQUEST # the map's plateau below 40 km/h; theoretical max_steer 2047
  EPS_STEER_DELTA_UP = 10         # request increase per refresh
  EPS_STEER_DELTA_DOWN = 10       # equal to the panda's max_rate_down, so driver-limit winddown frames pass
  # Between the map's knee and its plateau a request count moves the delivered torque a fifth to a quarter as far,
  # so a step there counts 2/7: 35 a frame inside it, the same ~9 delivered counts a frame as 10 below the knee.
  # request_deltas() and mazda.h's mazda_flat_span() are the two copies of this rule.
  STEER_DELTA_FLAT_NUM = 5        # counts added to a step ...
  STEER_DELTA_FLAT_DEN = 7        # ... per this many of its counts in that zone
  EPS_MAX_RT_DELTA = 320          # the panda's 250 ms allowance, widened by the same rule
  EPS_STEER_DRIVER_MULTIPLIER = 15
  # The EPS's own slew on delivered torque, per refresh: the command never leads what it applies.
  EPS_SLEW = SLEW_COUNTS_PER_S * DT_CTRL
  # The share of the command kept against an opposing driver torque (counts). The EPS drops LKAS for 3 s once its
  # filtered driver torque passes 30 counts here against its own LKAS torque for 1.5 s; all of it is given up first.
  STEER_OVERRIDE_BP = [STEER_DRIVER_ALLOWANCE, 27]
  STEER_OVERRIDE_V = [1., 0.]
  # params.toml's tunes are on upstream's 800 request counts. 800 requested is 800 x gain delivered, the map's
  # gain from 50 km/h (0.94) where single-number tunes are fitted: latAccelFactor x TUNE_SCALE, friction / TUNE_SCALE.
  TUNE_STEER_MAX = 800
  TUNE_SCALE = EPS_DELIVERED_MAX / (TUNE_STEER_MAX * small_signal_gain(100.))
  # A scale on the torque controller's kp: at a crawl this wheel sticks until ~450 counts and then slips, and the
  # EPS's slew takes 0.5-1 s to back off, so upstream's gain limit-cycles. Below 2 m/s it gives gain back.
  LOW_SPEED_KP_SCALE_LOOKUP = ([2., 3., 7.5], [0.6, 0.4, 1.])  # m/s, factor
  # torqued only learns from windows where |STEER_TORQUE_SENSOR|, smoothed over ~0.2 s, never goes over this. My hand
  # resting on the wheel reads 8-15 counts, under steeringPressed's 15, and that steady push was getting learned as the
  # car's own offset (one drive learned -0.12 m/s2 from my right hand). steeringPressed itself doesn't change.
  LEARNER_DRIVER_TORQUE_MAX = 5
  # The wheel-stop prediction's plant (wheel_stop.py, ZoomPilot by Zeph Leggett, 2026-12-07), fitted on a CX-5 2022 behind KSD5-3210X-C:
  # the slew is the firmware's (EPS_SLEW), the spring each car's own tune.
  WHEEL_STOP_DAMPING_LOOKUP = ([0.75, 1.6], [4.5, 2.5])  # m/s, delivered counts per deg/s of wheel rate
  WHEEL_STOP_LAG = 0.1                                   # s: the firmware answers a reversal in 12-40 ms; the rest is the loop
  WHEEL_STOP_SPRING_MIN = 3.5                            # delivered counts per deg: tyre scrub, what is left at a crawl
  WHEEL_STOP_SPEED_FADE = ([3., 4.5], [1., 0.])          # m/s, factor: above it the tune does as well on its own
  # The delivered ceiling by speed (m/s, counts): 1117 to 30 km/h, 995 at 40, 622 from 50. The torque controller limits
  # itself to it, so reaching it counts as saturation, and the torque bar is drawn against it.
  EPS_CEILING_LOOKUP = ceiling_lookup()
  # The EPS engaged but refusing torque (LKAS_BLOCK without TRACK_STATE) this long at road speed, with torque asked
  # for during it, is a lost steering stream: steerFaultTemporary.
  STEER_REFUSED_ALERT_T = 1.0
  STEER_REFUSED_ALERT_MIN_SPEED = 12. * CV.MPH_TO_MS

  # The angle EPS (angle.py, ZoomPilot by Zeph Leggett): the same numbers as ZoomPilot's, since they follow the EPS firmware.
  # The car's lane keep back on, the EPS holds LKAS_BLOCK for ~3 s whatever it is sent.
  LKAS_REARM_T = 3.0           # no lift of the block counts before this
  LKAS_REARM_FAULT_T = 4.0     # the block it raises is not a fault for this long
  # Not ready this long while openpilot's frames reach it, at road speed, is steerFaultTemporary.
  ANGLE_UNAVAILABLE_ALERT_T = 1.0
  # Until the first reference of the drive the same count waits this long instead, once (the longest logged took 2.71 s)
  ANGLE_FIRST_LATCH_ALERT_T = 3.0
  # A cause the EPS clears by itself may be shown silently for at most this long
  ANGLE_SELF_CLEARING_T = 5.0
  ANGLE_UNAVAILABLE_ALERT_MIN_SPEED = 12. * CV.MPH_TO_MS
  # The EPS's stock LKAS state is left below 0.5 km/h and entered again only after a debounce of up to 3.0 s (also after a
  # 1.5 s driver override), and the angle loop runs in that state. A block that began below ANGLE_INHIBIT_ORIGIN_SPEED is
  # the standby from a stop and counts only after ANGLE_STOCK_GATE_T in a row at the alert speed without a hand on the
  # wheel; one that began rolling counts after ANGLE_STOCK_GATE_T from its onset or the last hand on the wheel, and
  # nothing counts within ANGLE_STOCK_OVERRIDE_T of one.
  ANGLE_STOCK_GATE_T = 3.5
  ANGLE_INHIBIT_ORIGIN_SPEED = 1.0  # m/s
  ANGLE_STOCK_OVERRIDE_T = 5.0
  # openpilot's own frames count as reaching the EPS while the panda returned one (src 128) in this long
  ANGLE_OWN_FRAME_T = 0.1

  @classmethod
  def eps_torque_limit(cls, v_ego: float) -> float:
    """The most actuators.torque the steer-to-zero EPS delivers at this speed (m/s): 0.93 at low speed, 0.52 from 50 km/h."""
    return float(np.interp(v_ego, *cls.EPS_CEILING_LOOKUP)) / cls.EPS_DELIVERED_MAX

  @classmethod
  def request_delta(cls, last: int, new: int) -> int:
    """The step the panda allows from one request to the next: mazda_tx_hook's rate."""
    return (cls.EPS_STEER_DELTA_UP * cls.STEER_DELTA_FLAT_DEN + cls.STEER_DELTA_FLAT_NUM * flat_span(last, new)) // cls.STEER_DELTA_FLAT_DEN

  @classmethod
  @cache  # every frame; `last` is bounded by EPS_STEER_MAX
  def request_deltas(cls, last: int) -> tuple[int, int]:
    """(up, down): the largest steps from `last` away from zero and toward it that the panda allows. Every smaller
    step in the same direction is allowed too: a step's allowance grows by at most 5/7 of a count per count."""
    def largest(sign: int) -> int:
      step = cls.EPS_STEER_DELTA_UP
      while cls.request_delta(last, last + sign * (step + 1)) >= step + 1:
        step += 1
      return step
    away = 1 if last >= 0 else -1
    return largest(away), largest(-away)

  def __init__(self, CP):
    self.eps_envelope = bool(CP.flags & MazdaFlags.STEER_TO_ZERO_EPS)
    if not self.eps_envelope:
      return

    # STEER_MAX is now delivered torque; the request limits are applied separately in request space
    self.STEER_MAX = self.EPS_DELIVERED_MAX
    self.STEER_DELTA_UP = self.EPS_STEER_DELTA_UP
    self.STEER_DELTA_DOWN = self.EPS_STEER_DELTA_DOWN
    self.STEER_DRIVER_MULTIPLIER = self.EPS_STEER_DRIVER_MULTIPLIER

    # Limit against the worst of the recent driver-torque samples plus a margin, to stay inside the
    # panda's fresher driver-torque envelope
    self.STEER_DRIVER_SAMPLES = 10
    self.STEER_DRIVER_MARGIN = 2


@dataclass
class MazdaCarDocs(CarDocs):
  package: str = "All"
  car_parts: CarParts = field(default_factory=CarParts.common([CarHarness.mazda]))
  footnotes: list[Enum] = field(default_factory=lambda: [Footnote.COMMA_POWER_REQUIRED])
  requires_comma_power: bool = True


class Footnote(Enum):
  COMMA_POWER_REQUIRED = CarFootnote(
    "Mazda vehicles <b>require</b> comma power installation.",
    Column.MAKE, setup_note=True)


@dataclass(frozen=True, kw_only=True)
class MazdaCarSpecs(CarSpecs):
  tireStiffnessFactor: float = 0.7  # not optimized yet


class MazdaFlags(IntFlag):
  # Static flags
  # Gen 1 hardware: same CAN messages and same camera
  GEN1 = 1

  # A steer-to-zero EPS on a platform that runs its measured envelope (see eps_envelope below)
  STEER_TO_ZERO_EPS = 2

  # The modified KSD5 EPS with the angle loop inside it (angle.py, ZoomPilot by Zeph Leggett): openpilot steers by angle
  ANGLE_EPS = 128
  # With ANGLE_EPS: the EPS answers V6's part number (V6_EPS_FW), so its build has to be V6's
  ANGLE_EPS_V6 = 1024
  # With ANGLE_EPS_V6: "Steer by Angle" is off, and V6 never steers by torque, so openpilot doesn't steer (angle_mode.py)
  V6_ANGLE_MODE_OFF = 65536


class MazdaSafetyFlags(IntFlag):
  # Selects mazda.h's measured EPS envelope
  EPS_HW = 2
  # The angle EPS: 0x243 carries angle frames only (mazda_angle.h)
  ANGLE = 64


EPS_FLAGS = MazdaFlags.STEER_TO_ZERO_EPS | MazdaFlags.ANGLE_EPS | MazdaFlags.ANGLE_EPS_V6 | MazdaFlags.V6_ANGLE_MODE_OFF


def base_flags(flags) -> int:
  # The platform's static flags without the per-car EPS bits
  return int(flags) & ~int(EPS_FLAGS)


@dataclass
class MazdaPlatformConfig(PlatformConfig):
  dbc_dict: DbcDict = field(default_factory=lambda: {Bus.pt: 'mazda_2017'})
  flags: int = MazdaFlags.GEN1


class CAR(Platforms):
  MAZDA_CX5 = MazdaPlatformConfig(
    [MazdaCarDocs("Mazda CX-5 2017-21")],
    MazdaCarSpecs(mass=3655 * CV.LB_TO_KG, wheelbase=2.7, steerRatio=15.5)
  )
  MAZDA_CX9 = MazdaPlatformConfig(
    [MazdaCarDocs("Mazda CX-9 2016-20")],
    MazdaCarSpecs(mass=4217 * CV.LB_TO_KG, wheelbase=3.1, steerRatio=17.6)
  )
  MAZDA_3 = MazdaPlatformConfig(
    [MazdaCarDocs("Mazda 3 2017-18")],
    MazdaCarSpecs(mass=2875 * CV.LB_TO_KG, wheelbase=2.7, steerRatio=14.0)
  )
  # Same as mazda_2017, plus the extra signals on my 2014 Mazda3 (SCBS lidar, i-ELOOP, gear). Shared signals decode the same.
  MAZDA_3_2014 = MazdaPlatformConfig(
    [MazdaCarDocs("Mazda 3 2014-16")],
    MAZDA_3.specs,
    dbc_dict={Bus.pt: 'mazda_2014'},
  )
  MAZDA_6 = MazdaPlatformConfig(
    [MazdaCarDocs("Mazda 6 2017-20")],
    MazdaCarSpecs(mass=3443 * CV.LB_TO_KG, wheelbase=2.83, steerRatio=15.5)
  )
  MAZDA_CX9_2021 = MazdaPlatformConfig(
    [MazdaCarDocs("Mazda CX-9 2021-23", video="https://youtu.be/dA3duO4a0O4")],
    MAZDA_CX9.specs
  )
  MAZDA_CX5_2022 = MazdaPlatformConfig(
    [MazdaCarDocs("Mazda CX-5 2022-25")],
    MAZDA_CX5.specs,
  )


# Every gen1 Mazda EPS is the same hardware. Whether it steers down to zero (no speed floor, no lockout) comes down to
# the firmware, so a swapped-in donor EPS brings that with it, and an older EPS in a 2022 CX-5 loses it.
STEER_TO_ZERO_EPS_FW = frozenset({
  b'K0A1-3210X-A-00\x00\x00\x00\x00\x00\x00\x00\x00\x00',  # CX-8 2023 (Japan)
  b'KBST-3210X-A-00\x00\x00\x00\x00\x00\x00\x00\x00\x00',  # CX-5 2022
  b'KSD5+3210X+C+00\x00\x00\x00\x00\x00\x00\x00\x00\x00',  # the angle EPS: KSD5-3210X-C plus the angle loop
  b'KSD5+3210X+D+00\x00\x00\x00\x00\x00\x00\x00\x00\x00',  # the same, V6
  b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00',  # CX-5 2022
})

# The angle EPS (ZoomPilot by Zeph Leggett): the image reports '+' where stock has '-'. Which build it is comes from its own
# telemetry (angle.py). With "Steer by Angle" off it steers by torque like the stock KSD5-C, but V6 never does: torque
# would use its raised limit table past all of V6's own checks, so it has a part number of its own (angle_mode.py).
# Any other '+' EPS is dashcam only.
V6_EPS_FW = b'KSD5+3210X+D+00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
ANGLE_EPS_FW = frozenset({
  b'KSD5+3210X+C+00\x00\x00\x00\x00\x00\x00\x00\x00\x00',
  V6_EPS_FW,
})

# Platforms that come with the steer-to-zero EPS from the factory. If the EPS can't be read we fall back to this.
STEER_TO_ZERO_PLATFORMS = frozenset({CAR.MAZDA_CX5_2022})


def older_eps_fw() -> frozenset[bytes]:
  # Every EPS version we've fingerprinted on the older platforms
  from opendbc.car.mazda.fingerprints import FW_VERSIONS
  return frozenset(v for ecus in FW_VERSIONS.values() for (ecu, _, _), versions in ecus.items() if ecu == Ecu.eps
                   for v in versions) - STEER_TO_ZERO_EPS_FW


def read_eps_fw(car_fw) -> set[bytes]:
  # Only count an actual read from the EPS: bus 0 at 0x730 (where FW_QUERY_CONFIG asks), and not logging-only.
  return {bytes(fw.fwVersion) for fw in car_fw
          if str(fw.ecu) == 'eps' and fw.address == 0x730 and fw.bus == 0 and fw.subAddress == 0 and not fw.logging}


def steer_to_zero_eps(candidate, car_fw) -> bool:
  eps_fw = read_eps_fw(car_fw)
  if not eps_fw:
    return candidate in STEER_TO_ZERO_PLATFORMS
  if eps_fw <= STEER_TO_ZERO_EPS_FW:
    return True
  # Anywhere else every answer has to be on the list, so a conflicting second answer keeps the limits. In a car that
  # came with the steer-to-zero EPS only a known older EPS takes it away, so a newer one nobody has listed yet keeps it.
  return candidate in STEER_TO_ZERO_PLATFORMS and eps_fw.isdisjoint(older_eps_fw())


# The stock AOL platforms (stock_aol.CARS). AOL requires safetyParam 0 and the bare GEN1 flags in the panda and in
# openpilot, so these keep upstream's envelope and fault handling until AOL learns the EPS bit.
EPS_ENVELOPE_EXCLUDED = frozenset({CAR.MAZDA_CX5, CAR.MAZDA_CX5_2022, CAR.MAZDA_CX9_2021})


def eps_envelope(candidate, car_fw) -> bool:
  # The EPS-model steering, its request envelope and the silent steer banner follow the steer-to-zero EPS. The angle
  # firmware has no camera handoff, so stock AOL can't run on those platforms with it and nothing is left to exclude.
  return steer_to_zero_eps(candidate, car_fw) and (candidate not in EPS_ENVELOPE_EXCLUDED or
                                                   not read_eps_fw(car_fw).isdisjoint(ANGLE_EPS_FW))


class LKAS_LIMITS:
  STEER_THRESHOLD = 15
  DISABLE_SPEED = 45    # kph
  ENABLE_SPEED = 52     # kph


class Buttons:
  NONE = 0
  SET_PLUS = 1
  SET_MINUS = 2
  RESUME = 3
  CANCEL = 4


FW_QUERY_CONFIG = FwQueryConfig(
  # '+' separators mark a modified EPS image (ANGLE_EPS_FW)
  fw_version_regex=br"[A-Z0-9+-]{11,16}\x00{8,13}",
  requests=[
    # TODO: check data to ensure ABS does not skip ISO-TP frames on bus 0
    Request(
      [StdQueries.MANUFACTURER_SOFTWARE_VERSION_REQUEST],
      [StdQueries.MANUFACTURER_SOFTWARE_VERSION_RESPONSE],
      bus=0,
    ),
  ],
)

DBC = CAR.create_dbc_map()
