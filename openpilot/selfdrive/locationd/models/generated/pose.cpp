#include "pose.h"

namespace {
#define DIM 18
#define EDIM 18
#define MEDIM 18
typedef void (*Hfun)(double *, double *, double *);
const static double MAHA_THRESH_4 = 7.814727903251177;
const static double MAHA_THRESH_10 = 7.814727903251177;
const static double MAHA_THRESH_13 = 7.814727903251177;
const static double MAHA_THRESH_14 = 7.814727903251177;

/******************************************************************************
 *                      Code generated with SymPy 1.14.0                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_683819771694077586) {
   out_683819771694077586[0] = delta_x[0] + nom_x[0];
   out_683819771694077586[1] = delta_x[1] + nom_x[1];
   out_683819771694077586[2] = delta_x[2] + nom_x[2];
   out_683819771694077586[3] = delta_x[3] + nom_x[3];
   out_683819771694077586[4] = delta_x[4] + nom_x[4];
   out_683819771694077586[5] = delta_x[5] + nom_x[5];
   out_683819771694077586[6] = delta_x[6] + nom_x[6];
   out_683819771694077586[7] = delta_x[7] + nom_x[7];
   out_683819771694077586[8] = delta_x[8] + nom_x[8];
   out_683819771694077586[9] = delta_x[9] + nom_x[9];
   out_683819771694077586[10] = delta_x[10] + nom_x[10];
   out_683819771694077586[11] = delta_x[11] + nom_x[11];
   out_683819771694077586[12] = delta_x[12] + nom_x[12];
   out_683819771694077586[13] = delta_x[13] + nom_x[13];
   out_683819771694077586[14] = delta_x[14] + nom_x[14];
   out_683819771694077586[15] = delta_x[15] + nom_x[15];
   out_683819771694077586[16] = delta_x[16] + nom_x[16];
   out_683819771694077586[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_8871308068828925587) {
   out_8871308068828925587[0] = -nom_x[0] + true_x[0];
   out_8871308068828925587[1] = -nom_x[1] + true_x[1];
   out_8871308068828925587[2] = -nom_x[2] + true_x[2];
   out_8871308068828925587[3] = -nom_x[3] + true_x[3];
   out_8871308068828925587[4] = -nom_x[4] + true_x[4];
   out_8871308068828925587[5] = -nom_x[5] + true_x[5];
   out_8871308068828925587[6] = -nom_x[6] + true_x[6];
   out_8871308068828925587[7] = -nom_x[7] + true_x[7];
   out_8871308068828925587[8] = -nom_x[8] + true_x[8];
   out_8871308068828925587[9] = -nom_x[9] + true_x[9];
   out_8871308068828925587[10] = -nom_x[10] + true_x[10];
   out_8871308068828925587[11] = -nom_x[11] + true_x[11];
   out_8871308068828925587[12] = -nom_x[12] + true_x[12];
   out_8871308068828925587[13] = -nom_x[13] + true_x[13];
   out_8871308068828925587[14] = -nom_x[14] + true_x[14];
   out_8871308068828925587[15] = -nom_x[15] + true_x[15];
   out_8871308068828925587[16] = -nom_x[16] + true_x[16];
   out_8871308068828925587[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_3872726354692004086) {
   out_3872726354692004086[0] = 1.0;
   out_3872726354692004086[1] = 0.0;
   out_3872726354692004086[2] = 0.0;
   out_3872726354692004086[3] = 0.0;
   out_3872726354692004086[4] = 0.0;
   out_3872726354692004086[5] = 0.0;
   out_3872726354692004086[6] = 0.0;
   out_3872726354692004086[7] = 0.0;
   out_3872726354692004086[8] = 0.0;
   out_3872726354692004086[9] = 0.0;
   out_3872726354692004086[10] = 0.0;
   out_3872726354692004086[11] = 0.0;
   out_3872726354692004086[12] = 0.0;
   out_3872726354692004086[13] = 0.0;
   out_3872726354692004086[14] = 0.0;
   out_3872726354692004086[15] = 0.0;
   out_3872726354692004086[16] = 0.0;
   out_3872726354692004086[17] = 0.0;
   out_3872726354692004086[18] = 0.0;
   out_3872726354692004086[19] = 1.0;
   out_3872726354692004086[20] = 0.0;
   out_3872726354692004086[21] = 0.0;
   out_3872726354692004086[22] = 0.0;
   out_3872726354692004086[23] = 0.0;
   out_3872726354692004086[24] = 0.0;
   out_3872726354692004086[25] = 0.0;
   out_3872726354692004086[26] = 0.0;
   out_3872726354692004086[27] = 0.0;
   out_3872726354692004086[28] = 0.0;
   out_3872726354692004086[29] = 0.0;
   out_3872726354692004086[30] = 0.0;
   out_3872726354692004086[31] = 0.0;
   out_3872726354692004086[32] = 0.0;
   out_3872726354692004086[33] = 0.0;
   out_3872726354692004086[34] = 0.0;
   out_3872726354692004086[35] = 0.0;
   out_3872726354692004086[36] = 0.0;
   out_3872726354692004086[37] = 0.0;
   out_3872726354692004086[38] = 1.0;
   out_3872726354692004086[39] = 0.0;
   out_3872726354692004086[40] = 0.0;
   out_3872726354692004086[41] = 0.0;
   out_3872726354692004086[42] = 0.0;
   out_3872726354692004086[43] = 0.0;
   out_3872726354692004086[44] = 0.0;
   out_3872726354692004086[45] = 0.0;
   out_3872726354692004086[46] = 0.0;
   out_3872726354692004086[47] = 0.0;
   out_3872726354692004086[48] = 0.0;
   out_3872726354692004086[49] = 0.0;
   out_3872726354692004086[50] = 0.0;
   out_3872726354692004086[51] = 0.0;
   out_3872726354692004086[52] = 0.0;
   out_3872726354692004086[53] = 0.0;
   out_3872726354692004086[54] = 0.0;
   out_3872726354692004086[55] = 0.0;
   out_3872726354692004086[56] = 0.0;
   out_3872726354692004086[57] = 1.0;
   out_3872726354692004086[58] = 0.0;
   out_3872726354692004086[59] = 0.0;
   out_3872726354692004086[60] = 0.0;
   out_3872726354692004086[61] = 0.0;
   out_3872726354692004086[62] = 0.0;
   out_3872726354692004086[63] = 0.0;
   out_3872726354692004086[64] = 0.0;
   out_3872726354692004086[65] = 0.0;
   out_3872726354692004086[66] = 0.0;
   out_3872726354692004086[67] = 0.0;
   out_3872726354692004086[68] = 0.0;
   out_3872726354692004086[69] = 0.0;
   out_3872726354692004086[70] = 0.0;
   out_3872726354692004086[71] = 0.0;
   out_3872726354692004086[72] = 0.0;
   out_3872726354692004086[73] = 0.0;
   out_3872726354692004086[74] = 0.0;
   out_3872726354692004086[75] = 0.0;
   out_3872726354692004086[76] = 1.0;
   out_3872726354692004086[77] = 0.0;
   out_3872726354692004086[78] = 0.0;
   out_3872726354692004086[79] = 0.0;
   out_3872726354692004086[80] = 0.0;
   out_3872726354692004086[81] = 0.0;
   out_3872726354692004086[82] = 0.0;
   out_3872726354692004086[83] = 0.0;
   out_3872726354692004086[84] = 0.0;
   out_3872726354692004086[85] = 0.0;
   out_3872726354692004086[86] = 0.0;
   out_3872726354692004086[87] = 0.0;
   out_3872726354692004086[88] = 0.0;
   out_3872726354692004086[89] = 0.0;
   out_3872726354692004086[90] = 0.0;
   out_3872726354692004086[91] = 0.0;
   out_3872726354692004086[92] = 0.0;
   out_3872726354692004086[93] = 0.0;
   out_3872726354692004086[94] = 0.0;
   out_3872726354692004086[95] = 1.0;
   out_3872726354692004086[96] = 0.0;
   out_3872726354692004086[97] = 0.0;
   out_3872726354692004086[98] = 0.0;
   out_3872726354692004086[99] = 0.0;
   out_3872726354692004086[100] = 0.0;
   out_3872726354692004086[101] = 0.0;
   out_3872726354692004086[102] = 0.0;
   out_3872726354692004086[103] = 0.0;
   out_3872726354692004086[104] = 0.0;
   out_3872726354692004086[105] = 0.0;
   out_3872726354692004086[106] = 0.0;
   out_3872726354692004086[107] = 0.0;
   out_3872726354692004086[108] = 0.0;
   out_3872726354692004086[109] = 0.0;
   out_3872726354692004086[110] = 0.0;
   out_3872726354692004086[111] = 0.0;
   out_3872726354692004086[112] = 0.0;
   out_3872726354692004086[113] = 0.0;
   out_3872726354692004086[114] = 1.0;
   out_3872726354692004086[115] = 0.0;
   out_3872726354692004086[116] = 0.0;
   out_3872726354692004086[117] = 0.0;
   out_3872726354692004086[118] = 0.0;
   out_3872726354692004086[119] = 0.0;
   out_3872726354692004086[120] = 0.0;
   out_3872726354692004086[121] = 0.0;
   out_3872726354692004086[122] = 0.0;
   out_3872726354692004086[123] = 0.0;
   out_3872726354692004086[124] = 0.0;
   out_3872726354692004086[125] = 0.0;
   out_3872726354692004086[126] = 0.0;
   out_3872726354692004086[127] = 0.0;
   out_3872726354692004086[128] = 0.0;
   out_3872726354692004086[129] = 0.0;
   out_3872726354692004086[130] = 0.0;
   out_3872726354692004086[131] = 0.0;
   out_3872726354692004086[132] = 0.0;
   out_3872726354692004086[133] = 1.0;
   out_3872726354692004086[134] = 0.0;
   out_3872726354692004086[135] = 0.0;
   out_3872726354692004086[136] = 0.0;
   out_3872726354692004086[137] = 0.0;
   out_3872726354692004086[138] = 0.0;
   out_3872726354692004086[139] = 0.0;
   out_3872726354692004086[140] = 0.0;
   out_3872726354692004086[141] = 0.0;
   out_3872726354692004086[142] = 0.0;
   out_3872726354692004086[143] = 0.0;
   out_3872726354692004086[144] = 0.0;
   out_3872726354692004086[145] = 0.0;
   out_3872726354692004086[146] = 0.0;
   out_3872726354692004086[147] = 0.0;
   out_3872726354692004086[148] = 0.0;
   out_3872726354692004086[149] = 0.0;
   out_3872726354692004086[150] = 0.0;
   out_3872726354692004086[151] = 0.0;
   out_3872726354692004086[152] = 1.0;
   out_3872726354692004086[153] = 0.0;
   out_3872726354692004086[154] = 0.0;
   out_3872726354692004086[155] = 0.0;
   out_3872726354692004086[156] = 0.0;
   out_3872726354692004086[157] = 0.0;
   out_3872726354692004086[158] = 0.0;
   out_3872726354692004086[159] = 0.0;
   out_3872726354692004086[160] = 0.0;
   out_3872726354692004086[161] = 0.0;
   out_3872726354692004086[162] = 0.0;
   out_3872726354692004086[163] = 0.0;
   out_3872726354692004086[164] = 0.0;
   out_3872726354692004086[165] = 0.0;
   out_3872726354692004086[166] = 0.0;
   out_3872726354692004086[167] = 0.0;
   out_3872726354692004086[168] = 0.0;
   out_3872726354692004086[169] = 0.0;
   out_3872726354692004086[170] = 0.0;
   out_3872726354692004086[171] = 1.0;
   out_3872726354692004086[172] = 0.0;
   out_3872726354692004086[173] = 0.0;
   out_3872726354692004086[174] = 0.0;
   out_3872726354692004086[175] = 0.0;
   out_3872726354692004086[176] = 0.0;
   out_3872726354692004086[177] = 0.0;
   out_3872726354692004086[178] = 0.0;
   out_3872726354692004086[179] = 0.0;
   out_3872726354692004086[180] = 0.0;
   out_3872726354692004086[181] = 0.0;
   out_3872726354692004086[182] = 0.0;
   out_3872726354692004086[183] = 0.0;
   out_3872726354692004086[184] = 0.0;
   out_3872726354692004086[185] = 0.0;
   out_3872726354692004086[186] = 0.0;
   out_3872726354692004086[187] = 0.0;
   out_3872726354692004086[188] = 0.0;
   out_3872726354692004086[189] = 0.0;
   out_3872726354692004086[190] = 1.0;
   out_3872726354692004086[191] = 0.0;
   out_3872726354692004086[192] = 0.0;
   out_3872726354692004086[193] = 0.0;
   out_3872726354692004086[194] = 0.0;
   out_3872726354692004086[195] = 0.0;
   out_3872726354692004086[196] = 0.0;
   out_3872726354692004086[197] = 0.0;
   out_3872726354692004086[198] = 0.0;
   out_3872726354692004086[199] = 0.0;
   out_3872726354692004086[200] = 0.0;
   out_3872726354692004086[201] = 0.0;
   out_3872726354692004086[202] = 0.0;
   out_3872726354692004086[203] = 0.0;
   out_3872726354692004086[204] = 0.0;
   out_3872726354692004086[205] = 0.0;
   out_3872726354692004086[206] = 0.0;
   out_3872726354692004086[207] = 0.0;
   out_3872726354692004086[208] = 0.0;
   out_3872726354692004086[209] = 1.0;
   out_3872726354692004086[210] = 0.0;
   out_3872726354692004086[211] = 0.0;
   out_3872726354692004086[212] = 0.0;
   out_3872726354692004086[213] = 0.0;
   out_3872726354692004086[214] = 0.0;
   out_3872726354692004086[215] = 0.0;
   out_3872726354692004086[216] = 0.0;
   out_3872726354692004086[217] = 0.0;
   out_3872726354692004086[218] = 0.0;
   out_3872726354692004086[219] = 0.0;
   out_3872726354692004086[220] = 0.0;
   out_3872726354692004086[221] = 0.0;
   out_3872726354692004086[222] = 0.0;
   out_3872726354692004086[223] = 0.0;
   out_3872726354692004086[224] = 0.0;
   out_3872726354692004086[225] = 0.0;
   out_3872726354692004086[226] = 0.0;
   out_3872726354692004086[227] = 0.0;
   out_3872726354692004086[228] = 1.0;
   out_3872726354692004086[229] = 0.0;
   out_3872726354692004086[230] = 0.0;
   out_3872726354692004086[231] = 0.0;
   out_3872726354692004086[232] = 0.0;
   out_3872726354692004086[233] = 0.0;
   out_3872726354692004086[234] = 0.0;
   out_3872726354692004086[235] = 0.0;
   out_3872726354692004086[236] = 0.0;
   out_3872726354692004086[237] = 0.0;
   out_3872726354692004086[238] = 0.0;
   out_3872726354692004086[239] = 0.0;
   out_3872726354692004086[240] = 0.0;
   out_3872726354692004086[241] = 0.0;
   out_3872726354692004086[242] = 0.0;
   out_3872726354692004086[243] = 0.0;
   out_3872726354692004086[244] = 0.0;
   out_3872726354692004086[245] = 0.0;
   out_3872726354692004086[246] = 0.0;
   out_3872726354692004086[247] = 1.0;
   out_3872726354692004086[248] = 0.0;
   out_3872726354692004086[249] = 0.0;
   out_3872726354692004086[250] = 0.0;
   out_3872726354692004086[251] = 0.0;
   out_3872726354692004086[252] = 0.0;
   out_3872726354692004086[253] = 0.0;
   out_3872726354692004086[254] = 0.0;
   out_3872726354692004086[255] = 0.0;
   out_3872726354692004086[256] = 0.0;
   out_3872726354692004086[257] = 0.0;
   out_3872726354692004086[258] = 0.0;
   out_3872726354692004086[259] = 0.0;
   out_3872726354692004086[260] = 0.0;
   out_3872726354692004086[261] = 0.0;
   out_3872726354692004086[262] = 0.0;
   out_3872726354692004086[263] = 0.0;
   out_3872726354692004086[264] = 0.0;
   out_3872726354692004086[265] = 0.0;
   out_3872726354692004086[266] = 1.0;
   out_3872726354692004086[267] = 0.0;
   out_3872726354692004086[268] = 0.0;
   out_3872726354692004086[269] = 0.0;
   out_3872726354692004086[270] = 0.0;
   out_3872726354692004086[271] = 0.0;
   out_3872726354692004086[272] = 0.0;
   out_3872726354692004086[273] = 0.0;
   out_3872726354692004086[274] = 0.0;
   out_3872726354692004086[275] = 0.0;
   out_3872726354692004086[276] = 0.0;
   out_3872726354692004086[277] = 0.0;
   out_3872726354692004086[278] = 0.0;
   out_3872726354692004086[279] = 0.0;
   out_3872726354692004086[280] = 0.0;
   out_3872726354692004086[281] = 0.0;
   out_3872726354692004086[282] = 0.0;
   out_3872726354692004086[283] = 0.0;
   out_3872726354692004086[284] = 0.0;
   out_3872726354692004086[285] = 1.0;
   out_3872726354692004086[286] = 0.0;
   out_3872726354692004086[287] = 0.0;
   out_3872726354692004086[288] = 0.0;
   out_3872726354692004086[289] = 0.0;
   out_3872726354692004086[290] = 0.0;
   out_3872726354692004086[291] = 0.0;
   out_3872726354692004086[292] = 0.0;
   out_3872726354692004086[293] = 0.0;
   out_3872726354692004086[294] = 0.0;
   out_3872726354692004086[295] = 0.0;
   out_3872726354692004086[296] = 0.0;
   out_3872726354692004086[297] = 0.0;
   out_3872726354692004086[298] = 0.0;
   out_3872726354692004086[299] = 0.0;
   out_3872726354692004086[300] = 0.0;
   out_3872726354692004086[301] = 0.0;
   out_3872726354692004086[302] = 0.0;
   out_3872726354692004086[303] = 0.0;
   out_3872726354692004086[304] = 1.0;
   out_3872726354692004086[305] = 0.0;
   out_3872726354692004086[306] = 0.0;
   out_3872726354692004086[307] = 0.0;
   out_3872726354692004086[308] = 0.0;
   out_3872726354692004086[309] = 0.0;
   out_3872726354692004086[310] = 0.0;
   out_3872726354692004086[311] = 0.0;
   out_3872726354692004086[312] = 0.0;
   out_3872726354692004086[313] = 0.0;
   out_3872726354692004086[314] = 0.0;
   out_3872726354692004086[315] = 0.0;
   out_3872726354692004086[316] = 0.0;
   out_3872726354692004086[317] = 0.0;
   out_3872726354692004086[318] = 0.0;
   out_3872726354692004086[319] = 0.0;
   out_3872726354692004086[320] = 0.0;
   out_3872726354692004086[321] = 0.0;
   out_3872726354692004086[322] = 0.0;
   out_3872726354692004086[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_3095622253462521052) {
   out_3095622253462521052[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_3095622253462521052[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_3095622253462521052[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_3095622253462521052[3] = dt*state[12] + state[3];
   out_3095622253462521052[4] = dt*state[13] + state[4];
   out_3095622253462521052[5] = dt*state[14] + state[5];
   out_3095622253462521052[6] = state[6];
   out_3095622253462521052[7] = state[7];
   out_3095622253462521052[8] = state[8];
   out_3095622253462521052[9] = state[9];
   out_3095622253462521052[10] = state[10];
   out_3095622253462521052[11] = state[11];
   out_3095622253462521052[12] = state[12];
   out_3095622253462521052[13] = state[13];
   out_3095622253462521052[14] = state[14];
   out_3095622253462521052[15] = state[15];
   out_3095622253462521052[16] = state[16];
   out_3095622253462521052[17] = state[17];
}
void F_fun(double *state, double dt, double *out_4875431368101405895) {
   out_4875431368101405895[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_4875431368101405895[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_4875431368101405895[2] = 0;
   out_4875431368101405895[3] = 0;
   out_4875431368101405895[4] = 0;
   out_4875431368101405895[5] = 0;
   out_4875431368101405895[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_4875431368101405895[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_4875431368101405895[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_4875431368101405895[9] = 0;
   out_4875431368101405895[10] = 0;
   out_4875431368101405895[11] = 0;
   out_4875431368101405895[12] = 0;
   out_4875431368101405895[13] = 0;
   out_4875431368101405895[14] = 0;
   out_4875431368101405895[15] = 0;
   out_4875431368101405895[16] = 0;
   out_4875431368101405895[17] = 0;
   out_4875431368101405895[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_4875431368101405895[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_4875431368101405895[20] = 0;
   out_4875431368101405895[21] = 0;
   out_4875431368101405895[22] = 0;
   out_4875431368101405895[23] = 0;
   out_4875431368101405895[24] = 0;
   out_4875431368101405895[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_4875431368101405895[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_4875431368101405895[27] = 0;
   out_4875431368101405895[28] = 0;
   out_4875431368101405895[29] = 0;
   out_4875431368101405895[30] = 0;
   out_4875431368101405895[31] = 0;
   out_4875431368101405895[32] = 0;
   out_4875431368101405895[33] = 0;
   out_4875431368101405895[34] = 0;
   out_4875431368101405895[35] = 0;
   out_4875431368101405895[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_4875431368101405895[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_4875431368101405895[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_4875431368101405895[39] = 0;
   out_4875431368101405895[40] = 0;
   out_4875431368101405895[41] = 0;
   out_4875431368101405895[42] = 0;
   out_4875431368101405895[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_4875431368101405895[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_4875431368101405895[45] = 0;
   out_4875431368101405895[46] = 0;
   out_4875431368101405895[47] = 0;
   out_4875431368101405895[48] = 0;
   out_4875431368101405895[49] = 0;
   out_4875431368101405895[50] = 0;
   out_4875431368101405895[51] = 0;
   out_4875431368101405895[52] = 0;
   out_4875431368101405895[53] = 0;
   out_4875431368101405895[54] = 0;
   out_4875431368101405895[55] = 0;
   out_4875431368101405895[56] = 0;
   out_4875431368101405895[57] = 1;
   out_4875431368101405895[58] = 0;
   out_4875431368101405895[59] = 0;
   out_4875431368101405895[60] = 0;
   out_4875431368101405895[61] = 0;
   out_4875431368101405895[62] = 0;
   out_4875431368101405895[63] = 0;
   out_4875431368101405895[64] = 0;
   out_4875431368101405895[65] = 0;
   out_4875431368101405895[66] = dt;
   out_4875431368101405895[67] = 0;
   out_4875431368101405895[68] = 0;
   out_4875431368101405895[69] = 0;
   out_4875431368101405895[70] = 0;
   out_4875431368101405895[71] = 0;
   out_4875431368101405895[72] = 0;
   out_4875431368101405895[73] = 0;
   out_4875431368101405895[74] = 0;
   out_4875431368101405895[75] = 0;
   out_4875431368101405895[76] = 1;
   out_4875431368101405895[77] = 0;
   out_4875431368101405895[78] = 0;
   out_4875431368101405895[79] = 0;
   out_4875431368101405895[80] = 0;
   out_4875431368101405895[81] = 0;
   out_4875431368101405895[82] = 0;
   out_4875431368101405895[83] = 0;
   out_4875431368101405895[84] = 0;
   out_4875431368101405895[85] = dt;
   out_4875431368101405895[86] = 0;
   out_4875431368101405895[87] = 0;
   out_4875431368101405895[88] = 0;
   out_4875431368101405895[89] = 0;
   out_4875431368101405895[90] = 0;
   out_4875431368101405895[91] = 0;
   out_4875431368101405895[92] = 0;
   out_4875431368101405895[93] = 0;
   out_4875431368101405895[94] = 0;
   out_4875431368101405895[95] = 1;
   out_4875431368101405895[96] = 0;
   out_4875431368101405895[97] = 0;
   out_4875431368101405895[98] = 0;
   out_4875431368101405895[99] = 0;
   out_4875431368101405895[100] = 0;
   out_4875431368101405895[101] = 0;
   out_4875431368101405895[102] = 0;
   out_4875431368101405895[103] = 0;
   out_4875431368101405895[104] = dt;
   out_4875431368101405895[105] = 0;
   out_4875431368101405895[106] = 0;
   out_4875431368101405895[107] = 0;
   out_4875431368101405895[108] = 0;
   out_4875431368101405895[109] = 0;
   out_4875431368101405895[110] = 0;
   out_4875431368101405895[111] = 0;
   out_4875431368101405895[112] = 0;
   out_4875431368101405895[113] = 0;
   out_4875431368101405895[114] = 1;
   out_4875431368101405895[115] = 0;
   out_4875431368101405895[116] = 0;
   out_4875431368101405895[117] = 0;
   out_4875431368101405895[118] = 0;
   out_4875431368101405895[119] = 0;
   out_4875431368101405895[120] = 0;
   out_4875431368101405895[121] = 0;
   out_4875431368101405895[122] = 0;
   out_4875431368101405895[123] = 0;
   out_4875431368101405895[124] = 0;
   out_4875431368101405895[125] = 0;
   out_4875431368101405895[126] = 0;
   out_4875431368101405895[127] = 0;
   out_4875431368101405895[128] = 0;
   out_4875431368101405895[129] = 0;
   out_4875431368101405895[130] = 0;
   out_4875431368101405895[131] = 0;
   out_4875431368101405895[132] = 0;
   out_4875431368101405895[133] = 1;
   out_4875431368101405895[134] = 0;
   out_4875431368101405895[135] = 0;
   out_4875431368101405895[136] = 0;
   out_4875431368101405895[137] = 0;
   out_4875431368101405895[138] = 0;
   out_4875431368101405895[139] = 0;
   out_4875431368101405895[140] = 0;
   out_4875431368101405895[141] = 0;
   out_4875431368101405895[142] = 0;
   out_4875431368101405895[143] = 0;
   out_4875431368101405895[144] = 0;
   out_4875431368101405895[145] = 0;
   out_4875431368101405895[146] = 0;
   out_4875431368101405895[147] = 0;
   out_4875431368101405895[148] = 0;
   out_4875431368101405895[149] = 0;
   out_4875431368101405895[150] = 0;
   out_4875431368101405895[151] = 0;
   out_4875431368101405895[152] = 1;
   out_4875431368101405895[153] = 0;
   out_4875431368101405895[154] = 0;
   out_4875431368101405895[155] = 0;
   out_4875431368101405895[156] = 0;
   out_4875431368101405895[157] = 0;
   out_4875431368101405895[158] = 0;
   out_4875431368101405895[159] = 0;
   out_4875431368101405895[160] = 0;
   out_4875431368101405895[161] = 0;
   out_4875431368101405895[162] = 0;
   out_4875431368101405895[163] = 0;
   out_4875431368101405895[164] = 0;
   out_4875431368101405895[165] = 0;
   out_4875431368101405895[166] = 0;
   out_4875431368101405895[167] = 0;
   out_4875431368101405895[168] = 0;
   out_4875431368101405895[169] = 0;
   out_4875431368101405895[170] = 0;
   out_4875431368101405895[171] = 1;
   out_4875431368101405895[172] = 0;
   out_4875431368101405895[173] = 0;
   out_4875431368101405895[174] = 0;
   out_4875431368101405895[175] = 0;
   out_4875431368101405895[176] = 0;
   out_4875431368101405895[177] = 0;
   out_4875431368101405895[178] = 0;
   out_4875431368101405895[179] = 0;
   out_4875431368101405895[180] = 0;
   out_4875431368101405895[181] = 0;
   out_4875431368101405895[182] = 0;
   out_4875431368101405895[183] = 0;
   out_4875431368101405895[184] = 0;
   out_4875431368101405895[185] = 0;
   out_4875431368101405895[186] = 0;
   out_4875431368101405895[187] = 0;
   out_4875431368101405895[188] = 0;
   out_4875431368101405895[189] = 0;
   out_4875431368101405895[190] = 1;
   out_4875431368101405895[191] = 0;
   out_4875431368101405895[192] = 0;
   out_4875431368101405895[193] = 0;
   out_4875431368101405895[194] = 0;
   out_4875431368101405895[195] = 0;
   out_4875431368101405895[196] = 0;
   out_4875431368101405895[197] = 0;
   out_4875431368101405895[198] = 0;
   out_4875431368101405895[199] = 0;
   out_4875431368101405895[200] = 0;
   out_4875431368101405895[201] = 0;
   out_4875431368101405895[202] = 0;
   out_4875431368101405895[203] = 0;
   out_4875431368101405895[204] = 0;
   out_4875431368101405895[205] = 0;
   out_4875431368101405895[206] = 0;
   out_4875431368101405895[207] = 0;
   out_4875431368101405895[208] = 0;
   out_4875431368101405895[209] = 1;
   out_4875431368101405895[210] = 0;
   out_4875431368101405895[211] = 0;
   out_4875431368101405895[212] = 0;
   out_4875431368101405895[213] = 0;
   out_4875431368101405895[214] = 0;
   out_4875431368101405895[215] = 0;
   out_4875431368101405895[216] = 0;
   out_4875431368101405895[217] = 0;
   out_4875431368101405895[218] = 0;
   out_4875431368101405895[219] = 0;
   out_4875431368101405895[220] = 0;
   out_4875431368101405895[221] = 0;
   out_4875431368101405895[222] = 0;
   out_4875431368101405895[223] = 0;
   out_4875431368101405895[224] = 0;
   out_4875431368101405895[225] = 0;
   out_4875431368101405895[226] = 0;
   out_4875431368101405895[227] = 0;
   out_4875431368101405895[228] = 1;
   out_4875431368101405895[229] = 0;
   out_4875431368101405895[230] = 0;
   out_4875431368101405895[231] = 0;
   out_4875431368101405895[232] = 0;
   out_4875431368101405895[233] = 0;
   out_4875431368101405895[234] = 0;
   out_4875431368101405895[235] = 0;
   out_4875431368101405895[236] = 0;
   out_4875431368101405895[237] = 0;
   out_4875431368101405895[238] = 0;
   out_4875431368101405895[239] = 0;
   out_4875431368101405895[240] = 0;
   out_4875431368101405895[241] = 0;
   out_4875431368101405895[242] = 0;
   out_4875431368101405895[243] = 0;
   out_4875431368101405895[244] = 0;
   out_4875431368101405895[245] = 0;
   out_4875431368101405895[246] = 0;
   out_4875431368101405895[247] = 1;
   out_4875431368101405895[248] = 0;
   out_4875431368101405895[249] = 0;
   out_4875431368101405895[250] = 0;
   out_4875431368101405895[251] = 0;
   out_4875431368101405895[252] = 0;
   out_4875431368101405895[253] = 0;
   out_4875431368101405895[254] = 0;
   out_4875431368101405895[255] = 0;
   out_4875431368101405895[256] = 0;
   out_4875431368101405895[257] = 0;
   out_4875431368101405895[258] = 0;
   out_4875431368101405895[259] = 0;
   out_4875431368101405895[260] = 0;
   out_4875431368101405895[261] = 0;
   out_4875431368101405895[262] = 0;
   out_4875431368101405895[263] = 0;
   out_4875431368101405895[264] = 0;
   out_4875431368101405895[265] = 0;
   out_4875431368101405895[266] = 1;
   out_4875431368101405895[267] = 0;
   out_4875431368101405895[268] = 0;
   out_4875431368101405895[269] = 0;
   out_4875431368101405895[270] = 0;
   out_4875431368101405895[271] = 0;
   out_4875431368101405895[272] = 0;
   out_4875431368101405895[273] = 0;
   out_4875431368101405895[274] = 0;
   out_4875431368101405895[275] = 0;
   out_4875431368101405895[276] = 0;
   out_4875431368101405895[277] = 0;
   out_4875431368101405895[278] = 0;
   out_4875431368101405895[279] = 0;
   out_4875431368101405895[280] = 0;
   out_4875431368101405895[281] = 0;
   out_4875431368101405895[282] = 0;
   out_4875431368101405895[283] = 0;
   out_4875431368101405895[284] = 0;
   out_4875431368101405895[285] = 1;
   out_4875431368101405895[286] = 0;
   out_4875431368101405895[287] = 0;
   out_4875431368101405895[288] = 0;
   out_4875431368101405895[289] = 0;
   out_4875431368101405895[290] = 0;
   out_4875431368101405895[291] = 0;
   out_4875431368101405895[292] = 0;
   out_4875431368101405895[293] = 0;
   out_4875431368101405895[294] = 0;
   out_4875431368101405895[295] = 0;
   out_4875431368101405895[296] = 0;
   out_4875431368101405895[297] = 0;
   out_4875431368101405895[298] = 0;
   out_4875431368101405895[299] = 0;
   out_4875431368101405895[300] = 0;
   out_4875431368101405895[301] = 0;
   out_4875431368101405895[302] = 0;
   out_4875431368101405895[303] = 0;
   out_4875431368101405895[304] = 1;
   out_4875431368101405895[305] = 0;
   out_4875431368101405895[306] = 0;
   out_4875431368101405895[307] = 0;
   out_4875431368101405895[308] = 0;
   out_4875431368101405895[309] = 0;
   out_4875431368101405895[310] = 0;
   out_4875431368101405895[311] = 0;
   out_4875431368101405895[312] = 0;
   out_4875431368101405895[313] = 0;
   out_4875431368101405895[314] = 0;
   out_4875431368101405895[315] = 0;
   out_4875431368101405895[316] = 0;
   out_4875431368101405895[317] = 0;
   out_4875431368101405895[318] = 0;
   out_4875431368101405895[319] = 0;
   out_4875431368101405895[320] = 0;
   out_4875431368101405895[321] = 0;
   out_4875431368101405895[322] = 0;
   out_4875431368101405895[323] = 1;
}
void h_4(double *state, double *unused, double *out_5273774288094903391) {
   out_5273774288094903391[0] = state[6] + state[9];
   out_5273774288094903391[1] = state[7] + state[10];
   out_5273774288094903391[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_4928238905029559811) {
   out_4928238905029559811[0] = 0;
   out_4928238905029559811[1] = 0;
   out_4928238905029559811[2] = 0;
   out_4928238905029559811[3] = 0;
   out_4928238905029559811[4] = 0;
   out_4928238905029559811[5] = 0;
   out_4928238905029559811[6] = 1;
   out_4928238905029559811[7] = 0;
   out_4928238905029559811[8] = 0;
   out_4928238905029559811[9] = 1;
   out_4928238905029559811[10] = 0;
   out_4928238905029559811[11] = 0;
   out_4928238905029559811[12] = 0;
   out_4928238905029559811[13] = 0;
   out_4928238905029559811[14] = 0;
   out_4928238905029559811[15] = 0;
   out_4928238905029559811[16] = 0;
   out_4928238905029559811[17] = 0;
   out_4928238905029559811[18] = 0;
   out_4928238905029559811[19] = 0;
   out_4928238905029559811[20] = 0;
   out_4928238905029559811[21] = 0;
   out_4928238905029559811[22] = 0;
   out_4928238905029559811[23] = 0;
   out_4928238905029559811[24] = 0;
   out_4928238905029559811[25] = 1;
   out_4928238905029559811[26] = 0;
   out_4928238905029559811[27] = 0;
   out_4928238905029559811[28] = 1;
   out_4928238905029559811[29] = 0;
   out_4928238905029559811[30] = 0;
   out_4928238905029559811[31] = 0;
   out_4928238905029559811[32] = 0;
   out_4928238905029559811[33] = 0;
   out_4928238905029559811[34] = 0;
   out_4928238905029559811[35] = 0;
   out_4928238905029559811[36] = 0;
   out_4928238905029559811[37] = 0;
   out_4928238905029559811[38] = 0;
   out_4928238905029559811[39] = 0;
   out_4928238905029559811[40] = 0;
   out_4928238905029559811[41] = 0;
   out_4928238905029559811[42] = 0;
   out_4928238905029559811[43] = 0;
   out_4928238905029559811[44] = 1;
   out_4928238905029559811[45] = 0;
   out_4928238905029559811[46] = 0;
   out_4928238905029559811[47] = 1;
   out_4928238905029559811[48] = 0;
   out_4928238905029559811[49] = 0;
   out_4928238905029559811[50] = 0;
   out_4928238905029559811[51] = 0;
   out_4928238905029559811[52] = 0;
   out_4928238905029559811[53] = 0;
}
void h_10(double *state, double *unused, double *out_5722479623584514527) {
   out_5722479623584514527[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_5722479623584514527[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_5722479623584514527[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_8484575054245207600) {
   out_8484575054245207600[0] = 0;
   out_8484575054245207600[1] = 9.8100000000000005*cos(state[1]);
   out_8484575054245207600[2] = 0;
   out_8484575054245207600[3] = 0;
   out_8484575054245207600[4] = -state[8];
   out_8484575054245207600[5] = state[7];
   out_8484575054245207600[6] = 0;
   out_8484575054245207600[7] = state[5];
   out_8484575054245207600[8] = -state[4];
   out_8484575054245207600[9] = 0;
   out_8484575054245207600[10] = 0;
   out_8484575054245207600[11] = 0;
   out_8484575054245207600[12] = 1;
   out_8484575054245207600[13] = 0;
   out_8484575054245207600[14] = 0;
   out_8484575054245207600[15] = 1;
   out_8484575054245207600[16] = 0;
   out_8484575054245207600[17] = 0;
   out_8484575054245207600[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_8484575054245207600[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_8484575054245207600[20] = 0;
   out_8484575054245207600[21] = state[8];
   out_8484575054245207600[22] = 0;
   out_8484575054245207600[23] = -state[6];
   out_8484575054245207600[24] = -state[5];
   out_8484575054245207600[25] = 0;
   out_8484575054245207600[26] = state[3];
   out_8484575054245207600[27] = 0;
   out_8484575054245207600[28] = 0;
   out_8484575054245207600[29] = 0;
   out_8484575054245207600[30] = 0;
   out_8484575054245207600[31] = 1;
   out_8484575054245207600[32] = 0;
   out_8484575054245207600[33] = 0;
   out_8484575054245207600[34] = 1;
   out_8484575054245207600[35] = 0;
   out_8484575054245207600[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_8484575054245207600[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_8484575054245207600[38] = 0;
   out_8484575054245207600[39] = -state[7];
   out_8484575054245207600[40] = state[6];
   out_8484575054245207600[41] = 0;
   out_8484575054245207600[42] = state[4];
   out_8484575054245207600[43] = -state[3];
   out_8484575054245207600[44] = 0;
   out_8484575054245207600[45] = 0;
   out_8484575054245207600[46] = 0;
   out_8484575054245207600[47] = 0;
   out_8484575054245207600[48] = 0;
   out_8484575054245207600[49] = 0;
   out_8484575054245207600[50] = 1;
   out_8484575054245207600[51] = 0;
   out_8484575054245207600[52] = 0;
   out_8484575054245207600[53] = 1;
}
void h_13(double *state, double *unused, double *out_6996661899889830256) {
   out_6996661899889830256[0] = state[3];
   out_6996661899889830256[1] = state[4];
   out_6996661899889830256[2] = state[5];
}
void H_13(double *state, double *unused, double *out_1715965079697227010) {
   out_1715965079697227010[0] = 0;
   out_1715965079697227010[1] = 0;
   out_1715965079697227010[2] = 0;
   out_1715965079697227010[3] = 1;
   out_1715965079697227010[4] = 0;
   out_1715965079697227010[5] = 0;
   out_1715965079697227010[6] = 0;
   out_1715965079697227010[7] = 0;
   out_1715965079697227010[8] = 0;
   out_1715965079697227010[9] = 0;
   out_1715965079697227010[10] = 0;
   out_1715965079697227010[11] = 0;
   out_1715965079697227010[12] = 0;
   out_1715965079697227010[13] = 0;
   out_1715965079697227010[14] = 0;
   out_1715965079697227010[15] = 0;
   out_1715965079697227010[16] = 0;
   out_1715965079697227010[17] = 0;
   out_1715965079697227010[18] = 0;
   out_1715965079697227010[19] = 0;
   out_1715965079697227010[20] = 0;
   out_1715965079697227010[21] = 0;
   out_1715965079697227010[22] = 1;
   out_1715965079697227010[23] = 0;
   out_1715965079697227010[24] = 0;
   out_1715965079697227010[25] = 0;
   out_1715965079697227010[26] = 0;
   out_1715965079697227010[27] = 0;
   out_1715965079697227010[28] = 0;
   out_1715965079697227010[29] = 0;
   out_1715965079697227010[30] = 0;
   out_1715965079697227010[31] = 0;
   out_1715965079697227010[32] = 0;
   out_1715965079697227010[33] = 0;
   out_1715965079697227010[34] = 0;
   out_1715965079697227010[35] = 0;
   out_1715965079697227010[36] = 0;
   out_1715965079697227010[37] = 0;
   out_1715965079697227010[38] = 0;
   out_1715965079697227010[39] = 0;
   out_1715965079697227010[40] = 0;
   out_1715965079697227010[41] = 1;
   out_1715965079697227010[42] = 0;
   out_1715965079697227010[43] = 0;
   out_1715965079697227010[44] = 0;
   out_1715965079697227010[45] = 0;
   out_1715965079697227010[46] = 0;
   out_1715965079697227010[47] = 0;
   out_1715965079697227010[48] = 0;
   out_1715965079697227010[49] = 0;
   out_1715965079697227010[50] = 0;
   out_1715965079697227010[51] = 0;
   out_1715965079697227010[52] = 0;
   out_1715965079697227010[53] = 0;
}
void h_14(double *state, double *unused, double *out_6067444671017690854) {
   out_6067444671017690854[0] = state[6];
   out_6067444671017690854[1] = state[7];
   out_6067444671017690854[2] = state[8];
}
void H_14(double *state, double *unused, double *out_8011027337324932107) {
   out_8011027337324932107[0] = 0;
   out_8011027337324932107[1] = 0;
   out_8011027337324932107[2] = 0;
   out_8011027337324932107[3] = 0;
   out_8011027337324932107[4] = 0;
   out_8011027337324932107[5] = 0;
   out_8011027337324932107[6] = 1;
   out_8011027337324932107[7] = 0;
   out_8011027337324932107[8] = 0;
   out_8011027337324932107[9] = 0;
   out_8011027337324932107[10] = 0;
   out_8011027337324932107[11] = 0;
   out_8011027337324932107[12] = 0;
   out_8011027337324932107[13] = 0;
   out_8011027337324932107[14] = 0;
   out_8011027337324932107[15] = 0;
   out_8011027337324932107[16] = 0;
   out_8011027337324932107[17] = 0;
   out_8011027337324932107[18] = 0;
   out_8011027337324932107[19] = 0;
   out_8011027337324932107[20] = 0;
   out_8011027337324932107[21] = 0;
   out_8011027337324932107[22] = 0;
   out_8011027337324932107[23] = 0;
   out_8011027337324932107[24] = 0;
   out_8011027337324932107[25] = 1;
   out_8011027337324932107[26] = 0;
   out_8011027337324932107[27] = 0;
   out_8011027337324932107[28] = 0;
   out_8011027337324932107[29] = 0;
   out_8011027337324932107[30] = 0;
   out_8011027337324932107[31] = 0;
   out_8011027337324932107[32] = 0;
   out_8011027337324932107[33] = 0;
   out_8011027337324932107[34] = 0;
   out_8011027337324932107[35] = 0;
   out_8011027337324932107[36] = 0;
   out_8011027337324932107[37] = 0;
   out_8011027337324932107[38] = 0;
   out_8011027337324932107[39] = 0;
   out_8011027337324932107[40] = 0;
   out_8011027337324932107[41] = 0;
   out_8011027337324932107[42] = 0;
   out_8011027337324932107[43] = 0;
   out_8011027337324932107[44] = 1;
   out_8011027337324932107[45] = 0;
   out_8011027337324932107[46] = 0;
   out_8011027337324932107[47] = 0;
   out_8011027337324932107[48] = 0;
   out_8011027337324932107[49] = 0;
   out_8011027337324932107[50] = 0;
   out_8011027337324932107[51] = 0;
   out_8011027337324932107[52] = 0;
   out_8011027337324932107[53] = 0;
}
#include <eigen3/Eigen/Dense>
#include <iostream>

typedef Eigen::Matrix<double, DIM, DIM, Eigen::RowMajor> DDM;
typedef Eigen::Matrix<double, EDIM, EDIM, Eigen::RowMajor> EEM;
typedef Eigen::Matrix<double, DIM, EDIM, Eigen::RowMajor> DEM;

void predict(double *in_x, double *in_P, double *in_Q, double dt) {
  typedef Eigen::Matrix<double, MEDIM, MEDIM, Eigen::RowMajor> RRM;

  double nx[DIM] = {0};
  double in_F[EDIM*EDIM] = {0};

  // functions from sympy
  f_fun(in_x, dt, nx);
  F_fun(in_x, dt, in_F);


  EEM F(in_F);
  EEM P(in_P);
  EEM Q(in_Q);

  RRM F_main = F.topLeftCorner(MEDIM, MEDIM);
  P.topLeftCorner(MEDIM, MEDIM) = (F_main * P.topLeftCorner(MEDIM, MEDIM)) * F_main.transpose();
  P.topRightCorner(MEDIM, EDIM - MEDIM) = F_main * P.topRightCorner(MEDIM, EDIM - MEDIM);
  P.bottomLeftCorner(EDIM - MEDIM, MEDIM) = P.bottomLeftCorner(EDIM - MEDIM, MEDIM) * F_main.transpose();

  P = P + dt*Q;

  // copy out state
  memcpy(in_x, nx, DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
}

// note: extra_args dim only correct when null space projecting
// otherwise 1
template <int ZDIM, int EADIM, bool MAHA_TEST>
void update(double *in_x, double *in_P, Hfun h_fun, Hfun H_fun, Hfun Hea_fun, double *in_z, double *in_R, double *in_ea, double MAHA_THRESHOLD) {
  typedef Eigen::Matrix<double, ZDIM, ZDIM, Eigen::RowMajor> ZZM;
  typedef Eigen::Matrix<double, ZDIM, DIM, Eigen::RowMajor> ZDM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, EDIM, Eigen::RowMajor> XEM;
  //typedef Eigen::Matrix<double, EDIM, ZDIM, Eigen::RowMajor> EZM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, 1> X1M;
  typedef Eigen::Matrix<double, Eigen::Dynamic, Eigen::Dynamic, Eigen::RowMajor> XXM;

  double in_hx[ZDIM] = {0};
  double in_H[ZDIM * DIM] = {0};
  double in_H_mod[EDIM * DIM] = {0};
  double delta_x[EDIM] = {0};
  double x_new[DIM] = {0};


  // state x, P
  Eigen::Matrix<double, ZDIM, 1> z(in_z);
  EEM P(in_P);
  ZZM pre_R(in_R);

  // functions from sympy
  h_fun(in_x, in_ea, in_hx);
  H_fun(in_x, in_ea, in_H);
  ZDM pre_H(in_H);

  // get y (y = z - hx)
  Eigen::Matrix<double, ZDIM, 1> pre_y(in_hx); pre_y = z - pre_y;
  X1M y; XXM H; XXM R;
  if (Hea_fun){
    typedef Eigen::Matrix<double, ZDIM, EADIM, Eigen::RowMajor> ZAM;
    double in_Hea[ZDIM * EADIM] = {0};
    Hea_fun(in_x, in_ea, in_Hea);
    ZAM Hea(in_Hea);
    XXM A = Hea.transpose().fullPivLu().kernel();


    y = A.transpose() * pre_y;
    H = A.transpose() * pre_H;
    R = A.transpose() * pre_R * A;
  } else {
    y = pre_y;
    H = pre_H;
    R = pre_R;
  }
  // get modified H
  H_mod_fun(in_x, in_H_mod);
  DEM H_mod(in_H_mod);
  XEM H_err = H * H_mod;

  // Do mahalobis distance test
  if (MAHA_TEST){
    XXM a = (H_err * P * H_err.transpose() + R).inverse();
    double maha_dist = y.transpose() * a * y;
    if (maha_dist > MAHA_THRESHOLD){
      R = 1.0e16 * R;
    }
  }

  // Outlier resilient weighting
  double weight = 1;//(1.5)/(1 + y.squaredNorm()/R.sum());

  // kalman gains and I_KH
  XXM S = ((H_err * P) * H_err.transpose()) + R/weight;
  XEM KT = S.fullPivLu().solve(H_err * P.transpose());
  //EZM K = KT.transpose(); TODO: WHY DOES THIS NOT COMPILE?
  //EZM K = S.fullPivLu().solve(H_err * P.transpose()).transpose();
  //std::cout << "Here is the matrix rot:\n" << K << std::endl;
  EEM I_KH = Eigen::Matrix<double, EDIM, EDIM>::Identity() - (KT.transpose() * H_err);

  // update state by injecting dx
  Eigen::Matrix<double, EDIM, 1> dx(delta_x);
  dx  = (KT.transpose() * y);
  memcpy(delta_x, dx.data(), EDIM * sizeof(double));
  err_fun(in_x, delta_x, x_new);
  Eigen::Matrix<double, DIM, 1> x(x_new);

  // update cov
  P = ((I_KH * P) * I_KH.transpose()) + ((KT.transpose() * R) * KT);

  // copy out state
  memcpy(in_x, x.data(), DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
  memcpy(in_z, y.data(), y.rows() * sizeof(double));
}




}
extern "C" {

void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_4, H_4, NULL, in_z, in_R, in_ea, MAHA_THRESH_4);
}
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_10, H_10, NULL, in_z, in_R, in_ea, MAHA_THRESH_10);
}
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_13, H_13, NULL, in_z, in_R, in_ea, MAHA_THRESH_13);
}
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_14, H_14, NULL, in_z, in_R, in_ea, MAHA_THRESH_14);
}
void pose_err_fun(double *nom_x, double *delta_x, double *out_683819771694077586) {
  err_fun(nom_x, delta_x, out_683819771694077586);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_8871308068828925587) {
  inv_err_fun(nom_x, true_x, out_8871308068828925587);
}
void pose_H_mod_fun(double *state, double *out_3872726354692004086) {
  H_mod_fun(state, out_3872726354692004086);
}
void pose_f_fun(double *state, double dt, double *out_3095622253462521052) {
  f_fun(state,  dt, out_3095622253462521052);
}
void pose_F_fun(double *state, double dt, double *out_4875431368101405895) {
  F_fun(state,  dt, out_4875431368101405895);
}
void pose_h_4(double *state, double *unused, double *out_5273774288094903391) {
  h_4(state, unused, out_5273774288094903391);
}
void pose_H_4(double *state, double *unused, double *out_4928238905029559811) {
  H_4(state, unused, out_4928238905029559811);
}
void pose_h_10(double *state, double *unused, double *out_5722479623584514527) {
  h_10(state, unused, out_5722479623584514527);
}
void pose_H_10(double *state, double *unused, double *out_8484575054245207600) {
  H_10(state, unused, out_8484575054245207600);
}
void pose_h_13(double *state, double *unused, double *out_6996661899889830256) {
  h_13(state, unused, out_6996661899889830256);
}
void pose_H_13(double *state, double *unused, double *out_1715965079697227010) {
  H_13(state, unused, out_1715965079697227010);
}
void pose_h_14(double *state, double *unused, double *out_6067444671017690854) {
  h_14(state, unused, out_6067444671017690854);
}
void pose_H_14(double *state, double *unused, double *out_8011027337324932107) {
  H_14(state, unused, out_8011027337324932107);
}
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
}

const EKF pose = {
  .name = "pose",
  .kinds = { 4, 10, 13, 14 },
  .feature_kinds = {  },
  .f_fun = pose_f_fun,
  .F_fun = pose_F_fun,
  .err_fun = pose_err_fun,
  .inv_err_fun = pose_inv_err_fun,
  .H_mod_fun = pose_H_mod_fun,
  .predict = pose_predict,
  .hs = {
    { 4, pose_h_4 },
    { 10, pose_h_10 },
    { 13, pose_h_13 },
    { 14, pose_h_14 },
  },
  .Hs = {
    { 4, pose_H_4 },
    { 10, pose_H_10 },
    { 13, pose_H_13 },
    { 14, pose_H_14 },
  },
  .updates = {
    { 4, pose_update_4 },
    { 10, pose_update_10 },
    { 13, pose_update_13 },
    { 14, pose_update_14 },
  },
  .Hes = {
  },
  .sets = {
  },
  .extra_routines = {
  },
};

ekf_lib_init(pose)
