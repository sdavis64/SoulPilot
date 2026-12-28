#pragma once

#include "selfdrive/pandad/aol_protocol.h"

// 0 on the CX-5/CX-9, the EPS envelope alone (MAZDA_PARAM_EPS_HW) on the 2014 Mazda3, and both with the angle EPS
// (MAZDA_PARAM_ANGLE) on it
inline bool mazda_aol_param(uint16_t param) {
  return (param == 0U) || (param == 2U) || (param == 66U);
}

inline constexpr AolSafetyProfile MAZDA_AOL_PROFILE{13U, mazda_aol_param, true};
