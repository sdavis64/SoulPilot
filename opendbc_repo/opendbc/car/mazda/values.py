from dataclasses import dataclass, field
from enum import Enum, IntFlag

from opendbc.car import Bus, CarSpecs, DbcDict, PlatformConfig, Platforms
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.structs import CarParams
from opendbc.car.docs_definitions import CarFootnote, CarHarness, CarDocs, CarParts, Column
from opendbc.car.fw_query_definitions import FwQueryConfig, Request, StdQueries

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

  def __init__(self, CP):
    pass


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
  b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00',  # CX-5 2022
})

# Platforms that come with the steer-to-zero EPS from the factory. If the EPS can't be read we fall back to this.
STEER_TO_ZERO_PLATFORMS = frozenset({CAR.MAZDA_CX5_2022})


def older_eps_fw() -> frozenset[bytes]:
  # Every EPS version we've fingerprinted on the older platforms
  from opendbc.car.mazda.fingerprints import FW_VERSIONS
  return frozenset(v for ecus in FW_VERSIONS.values() for (ecu, _, _), versions in ecus.items() if ecu == Ecu.eps
                   for v in versions) - STEER_TO_ZERO_EPS_FW


def steer_to_zero_eps(candidate, car_fw) -> bool:
  # Only count an actual read from the EPS: bus 0 at 0x730 (where FW_QUERY_CONFIG asks), and not logging-only.
  eps_fw = {bytes(fw.fwVersion) for fw in car_fw
            if str(fw.ecu) == 'eps' and fw.address == 0x730 and fw.bus == 0 and fw.subAddress == 0 and not fw.logging}
  if not eps_fw:
    return candidate in STEER_TO_ZERO_PLATFORMS
  if eps_fw <= STEER_TO_ZERO_EPS_FW:
    return True
  # Anywhere else every answer has to be on the list, so a conflicting second answer keeps the limits. In a car that
  # came with the steer-to-zero EPS only a known older EPS takes it away, so a newer one nobody has listed yet keeps it.
  return candidate in STEER_TO_ZERO_PLATFORMS and eps_fw.isdisjoint(older_eps_fw())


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
  fw_version_regex=br"[A-Z0-9-]{11,16}\x00{8,13}",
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
