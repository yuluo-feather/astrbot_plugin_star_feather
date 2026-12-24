const SYNODIC_MONTH = 29.530588861;
const J2000_NEW_MOON = 2451550.09766;
const RAD = Math.PI / 180;

function sinDeg(value) {
  return Math.sin(value * RAD);
}

function cosDeg(value) {
  return Math.cos(value * RAD);
}

function wrapDegrees(value) {
  return ((value % 360) + 360) % 360;
}

// Meeus, Astronomical Algorithms: true new-moon time, used for lunar age.
function newMoonJd(k) {
  const T = k / 1236.85;
  const T2 = T * T;
  const T3 = T2 * T;
  const T4 = T3 * T;
  const E = 1 - 0.002516 * T - 0.0000074 * T2;
  const M = 2.5534 + 29.10535670 * k - 0.0000014 * T2 - 0.00000011 * T3;
  const Mp = 201.5643 + 385.81693528 * k + 0.0107582 * T2
    + 0.00001238 * T3 - 0.000000058 * T4;
  const F = 160.7108 + 390.67050284 * k - 0.0016118 * T2
    - 0.00000227 * T3 + 0.000000011 * T4;
  const Omega = 124.7746 - 1.56375588 * k + 0.0020672 * T2 + 0.00000215 * T3;
  const mean = J2000_NEW_MOON + SYNODIC_MONTH * k + 0.00015437 * T2
    - 0.000000150 * T3 + 0.00000000073 * T4;
  let correction = -0.40720 * sinDeg(Mp)
    + 0.17241 * E * sinDeg(M)
    + 0.01608 * sinDeg(2 * Mp)
    + 0.01039 * sinDeg(2 * F)
    + 0.00739 * E * sinDeg(Mp - M)
    - 0.00514 * E * sinDeg(Mp + M)
    + 0.00208 * E * E * sinDeg(2 * M)
    - 0.00111 * sinDeg(Mp - 2 * F)
    - 0.00057 * sinDeg(Mp + 2 * F)
    + 0.00056 * E * sinDeg(2 * Mp + M)
    - 0.00042 * sinDeg(3 * Mp)
    + 0.00042 * E * sinDeg(M + 2 * F)
    + 0.00038 * E * sinDeg(M - 2 * F)
    - 0.00024 * E * sinDeg(2 * Mp - M)
    - 0.00017 * sinDeg(Omega)
    - 0.00007 * sinDeg(Mp + 2 * M)
    + 0.00004 * sinDeg(2 * Mp - 2 * F)
    + 0.00004 * sinDeg(3 * M)
    + 0.00003 * sinDeg(Mp + M - 2 * F)
    + 0.00003 * sinDeg(2 * Mp + 2 * F)
    - 0.00003 * sinDeg(Mp + M + 2 * F)
    + 0.00003 * sinDeg(Mp - M + 2 * F)
    - 0.00002 * sinDeg(Mp - M - 2 * F)
    - 0.00002 * sinDeg(3 * Mp + M);
  const planetary = [
    [299.77, 0.107408, 0.000325], [251.88, 0.016321, 0.000165],
    [251.83, 26.651886, 0.000164], [349.42, 36.412478, 0.000126],
    [84.66, 18.206239, 0.000110], [141.74, 53.303771, 0.000062],
    [207.14, 2.453732, 0.000060], [154.84, 7.306860, 0.000056],
    [34.52, 27.261239, 0.000047], [207.19, 0.121824, 0.000042],
    [291.34, 1.844379, 0.000040], [161.72, 24.198154, 0.000037],
    [239.56, 25.513099, 0.000035], [331.55, 3.592518, 0.000023],
  ];
  for (const [base, rate, amplitude] of planetary) {
    correction += amplitude * sinDeg(base + rate * k);
  }
  return mean + correction;
}

// Meeus lunar longitude periodic terms (degrees, arcsecond coefficients).
const LUNAR_LONGITUDE_TERMS = [
  [0, 0, 1, 0, 6288774], [2, 0, -1, 0, 1274027],
  [2, 0, 0, 0, 658314], [0, 0, 2, 0, 213618],
  [0, 1, 0, 0, -185116], [0, 0, 0, 2, -114332],
  [2, 0, -2, 0, 58793], [2, -1, -1, 0, 57066],
  [2, 0, 1, 0, 53322], [2, -1, 0, 0, 45758],
  [0, 1, -1, 0, -40923], [1, 0, 0, 0, -34720],
  [0, 1, 1, 0, -30383], [2, 0, 0, -2, 15327],
  [0, 0, 1, 2, -12528], [0, 0, 1, -2, 10980],
  [4, 0, -1, 0, 10675], [0, 0, 3, 0, 10034],
  [4, 0, -2, 0, 8548], [2, 1, -1, 0, -7888],
  [2, 1, 0, 0, -6766], [1, 0, -1, 0, -5163],
  [1, 1, 0, 0, 4987], [2, -1, 1, 0, 4036],
  [2, 0, 2, 0, 3994], [4, 0, 0, 0, 3861],
  [2, 0, -3, 0, 3665], [0, 1, -2, 0, -2689],
  [2, 0, -1, 2, -2602], [2, -1, -2, 0, 2390],
  [1, 0, 1, 0, -2348], [2, -2, 0, 0, 2236],
  [0, 1, 2, 0, -2120], [0, 2, 0, 0, -2069],
  [2, -2, -1, 0, 2048], [2, 0, 1, -2, -1773],
  [2, 0, 0, 2, -1595], [4, -1, -1, 0, 1215],
  [0, 0, 2, 2, -1110], [3, 0, -1, 0, -892],
  [2, 1, 1, 0, -810], [4, -1, -2, 0, 759],
  [0, 2, -1, 0, -713], [2, 2, -1, 0, -700],
  [2, 1, -2, 0, 691], [2, -1, 0, -2, 596],
  [4, 0, 1, 0, 549], [0, 0, 4, 0, 537],
  [4, -1, 0, 0, 520], [1, 0, -2, 0, -487],
  [2, 1, 0, -2, -399], [0, 0, 2, -2, -381],
  [1, 1, 1, 0, 351], [3, 0, -2, 0, -340],
  [4, 0, -3, 0, 330], [2, -1, 2, 0, 327],
  [0, 2, 1, 0, -323], [1, 1, -1, 0, 299],
  [2, 0, 3, 0, 294], [2, 0, -1, -2, 0],
];

function apparentElongation(jd) {
  const T = (jd - 2451545) / 36525;
  const T2 = T * T;
  const T3 = T2 * T;
  const T4 = T3 * T;

  const sunMeanLongitude = wrapDegrees(
    280.46646 + 36000.76983 * T + 0.0003032 * T2,
  );
  const sunMeanAnomaly = 357.52911 + 35999.05029 * T - 0.0001537 * T2 + T3 / 24490000;
  const sunCenter = (1.914602 - 0.004817 * T - 0.000014 * T2) * sinDeg(sunMeanAnomaly)
    + (0.019993 - 0.000101 * T) * sinDeg(2 * sunMeanAnomaly)
    + 0.000289 * sinDeg(3 * sunMeanAnomaly);
  const omega = 125.04 - 1934.136 * T;
  const sunLongitude = wrapDegrees(sunMeanLongitude + sunCenter - 0.00569 - 0.00478 * sinDeg(omega));

  const moonMeanLongitude = 218.3164477 + 481267.88123421 * T
    - 0.0015786 * T2 + T3 / 538841 - T4 / 65194000;
  const D = 297.8501921 + 445267.1114034 * T - 0.0018819 * T2
    + T3 / 545868 - T4 / 113065000;
  const M = sunMeanAnomaly;
  const Mp = 134.9633964 + 477198.8675055 * T + 0.0087414 * T2
    + T3 / 69699 - T4 / 14712000;
  const F = 93.2720950 + 483202.0175233 * T - 0.0036539 * T2
    - T3 / 3526000 + T4 / 863310000;
  const E = 1 - 0.002516 * T - 0.0000074 * T2;

  let longitudeCorrection = 0;
  for (const [d, m, mp, f, coefficient] of LUNAR_LONGITUDE_TERMS) {
    longitudeCorrection += coefficient * E ** Math.abs(m)
      * sinDeg(d * D + m * M + mp * Mp + f * F);
  }
  const A1 = 119.75 + 131.849 * T;
  const A2 = 53.09 + 479264.290 * T;
  const A3 = 313.45 + 481266.484 * T;
  longitudeCorrection += 3958 * sinDeg(A1)
    + 1962 * sinDeg(moonMeanLongitude - F)
    + 318 * sinDeg(A2);
  const nutation = (
    -17.20 * sinDeg(omega)
    - 1.32 * sinDeg(2 * sunMeanLongitude)
    - 0.23 * sinDeg(2 * moonMeanLongitude)
    + 0.21 * sinDeg(2 * omega)
  ) / 3600;
  const moonLongitude = wrapDegrees(moonMeanLongitude + longitudeCorrection / 1000000 + nutation);
  return wrapDegrees(moonLongitude - sunLongitude);
}

function phaseLabel(elongation) {
  if (elongation < 2 || elongation >= 358) return ["new", "新月"];
  if (elongation < 88) return ["waxing-crescent", "娥眉月"];
  if (elongation <= 92) return ["first-quarter", "上弦月"];
  if (elongation < 178) return ["waxing-gibbous", "盈凸月"];
  if (elongation <= 182) return ["full", "满月"];
  if (elongation < 268) return ["waning-gibbous", "亏凸月"];
  if (elongation <= 272) return ["last-quarter", "下弦月"];
  return ["waning-crescent", "残月"];
}

function moonLimbPath(phase) {
  const waxing = phase < 0.5;
  const rx = Math.abs(Math.cos(2 * Math.PI * phase)) * 50;
  const sweep = waxing ? (phase < 0.25 ? 0 : 1) : (phase < 0.75 ? 0 : 1);
  const outerSweep = waxing ? 1 : 0;
  const terminator = rx < 0.01
    ? "L 50 0"
    : `A ${rx.toFixed(3)} 50 0 0 ${sweep} 50 0`;
  return `M 50 0 A 50 50 0 0 ${outerSweep} 50 100 ${terminator} Z`;
}

export function calculateMoonPhase(date = new Date()) {
  const jd = date.getTime() / 86400000 + 2440587.5;
  let lunation = Math.floor((jd - J2000_NEW_MOON) / SYNODIC_MONTH);
  while (newMoonJd(lunation) > jd) lunation -= 1;
  while (newMoonJd(lunation + 1) <= jd) lunation += 1;

  const previousNewMoon = newMoonJd(lunation);
  const elongation = apparentElongation(jd);
  const phase = elongation / 360;
  const illumination = (1 - Math.cos(elongation * RAD)) / 2;
  const [key, name] = phaseLabel(elongation);
  return {
    key,
    name,
    phase,
    waxing: phase < 0.5,
    elongation,
    illumination,
    illuminationPercent: Math.round(illumination * 1000) / 10,
    ageDays: jd - previousNewMoon,
    path: moonLimbPath(phase),
  };
}
