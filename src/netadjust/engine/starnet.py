"""STAR*NET .dat import.

Parses the conventional STAR*NET data-file forms into a NetAdjust Project
and returns an ImportReport that accounts for every non-blank line:
each line is recorded as imported, converted (imported with a documented
transformation or a default applied), or skipped (with its line number
and the raw text). Nothing is silently dropped.

Supported (the common documented STAR*NET forms):

  Inline commands (leading '.'):
    .UNITS METERS|FEET      project units (default METERS)
    .ORDER NE|EN            coordinate order on C lines (default NE);
                            .ORDER also accepts the point-order tokens
                            ATFROMTO / FROMATTO for measurement records
                            (MicroSurvey Import Guide, Carlson page);
                            both token kinds may appear in one .ORDER
    .ANGLES DMS|DD          angle input mode (default DMS)
    .INSTRUMENT name a c p  default standard errors from an instrument
                            record: angle (arcsec), distance constant,
                            distance ppm — the distance default expands
                            per observation as const + ppm * dist
    .DELTA ...              accepted, no effect on the import
    other commands          reported as skipped (no NetAdjust meaning,
                            or unsupported)

  Data lines (station sets are hyphenated, STAR*NET style):
    C pt N E [elev] [!]     coordinates ('!' — or '*' — holds them fixed;
                            order per .ORDER; elev also sets the height)
    E pt elev [!]           elevation only
    D frm-to dist [se]      horizontal distance
    A bs-at-fs angle [se"]  horizontal angle at the middle station
    B frm-to bearing [se"]  azimuth (DMS / decimal) or quadrant bearing
                            (N45-30-00E), converted to an azimuth (D3)
    M at-to dir [se"]       direction; consecutive M lines from one
                            station form one setup (shared orientation
                            unknown); a new station or an intervening
                            record starts a new setup
    L frm-to dh [w]         differential level height difference. The
                            optional third field is NOT a standard error:
                            per MicroSurvey's Import Guide (leveling,
                            "Legacy Manual Notes") it is the weighting
                            value — the distance between the benchmarks
                            or the number of turns — and the sigma is
                            derived as LEVEL_COEF * sqrt(w). With no
                            third field the flat documented default
                            sigma applies.
    HD frm-to dh [w]        same as L (HD itself is not vendor-
                            documented; kept as an alias)

  '#' starts a comment; text after '&' on a data line is a descriptor
  and is ignored. Angles are DMS strings (DDD-MM-SS.s) unless .ANGLES DD
  is in effect; angular standard errors are in arcseconds; distance and
  height-difference standard errors are in project units.

Missing precisions (Decision D4): a record with no standard error uses
the current .INSTRUMENT/default value if one was declared, otherwise the
documented NetAdjust defaults below; either way the line is reported as
"converted" with a note naming the sigma that was applied.

Known STAR*NET records that are deliberately NOT imported (each is
reported as skipped with a specific note, never as "unrecognised"):
PH (geodetic lat/lon/ellipsoid-height position), SS (sideshot),
TB/T/TE (traverse records — documented family, not yet implemented),
DV (3D slope/zenith), V (zenith angle). See KNOWN_UNSUPPORTED.

GPS vectors (STAR*NET presentations vary by version and exporter; the
supported presentation is the G/G2 pair below — anything else is
reported as skipped rather than guessed):

  G frm-to dE dN dH           baseline components (project units)
  G2 ee en eh nn nh hh        the vector's full 3x3 covariance, on the
                              line immediately following its G line

A G line with no following G2 line is reported as unimportable: no
covariance is ever invented for a GPS vector (Decision D4).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from .angles import RAD_PER_ARCSEC, parse_angle
from .models import (
    AngleObs,
    AzimuthObs,
    DirectionObs,
    DistanceObs,
    GpsVectorObs,
    HeightDiffObs,
    Point,
    Project,
)

# Documented NetAdjust defaults (Decision D4), used only when neither the
# record nor the file states a precision; always flagged in the report.
DEFAULT_DIST_SIGMA = 0.005  # project units
DEFAULT_ANGLE_SIGMA_ARCSEC = 5.0
DEFAULT_LEVEL_SIGMA = 0.003  # project units; for an L record carrying a
# weighting value w (distance or turns) it is the coefficient in
# sigma = DEFAULT_LEVEL_SIGMA * sqrt(w) — the STAR*NET level weighting
# model, in which precision degrades with the square root of the run
# length / number of turns (MicroSurvey Import Guide, leveling pages).

# STAR*NET record types documented by MicroSurvey (Import Guide) that
# this importer deliberately does not convert. Each is reported as
# skipped with the specific reason below.
KNOWN_UNSUPPORTED = {
    "PH": "geodetic position record (latitude, longitude, ellipsoid "
          "height): NetAdjust is a grid (E/N) engine — supply grid "
          "coordinates on a C line instead; nothing was imported",
    "SS": "sideshot record: in STAR*NET a sideshot computes a point "
          "outside the adjusted network; not a network observation",
    "TB": "traverse record (begin traverse): documented STAR*NET "
          "record family, not yet implemented in this importer",
    "T": "traverse record: documented STAR*NET record family, not yet "
         "implemented in this importer",
    "TE": "traverse record (end traverse): documented STAR*NET record "
          "family, not yet implemented in this importer",
    "DV": "3D record (slope distance and/or zenith angle): NetAdjust "
          "v1.1 adjusts 2D + 1D only — reduce to horizontal and use "
          "D/A records instead",
    "V": "zenith-angle record: a 3D observation, out of scope for the "
         "2D + 1D engine",
}

_QUADRANT_RE = re.compile(r"^([NS])([0-9]+(?:\.[0-9]+)?(?:-[0-9]{1,2}-[0-9]+(?:\.[0-9]+)?)?)([EW])$", re.IGNORECASE)


@dataclass
class ImportEntry:
    line_no: int
    raw: str
    status: str  # "imported" | "converted" | "skipped"
    note: str = ""


@dataclass
class ImportReport:
    entries: list[ImportEntry] = field(default_factory=list)

    def add(self, line_no: int, raw: str, status: str, note: str = "") -> None:
        self.entries.append(ImportEntry(line_no, raw, status, note))

    def counts(self) -> dict[str, int]:
        out = {"imported": 0, "converted": 0, "skipped": 0}
        for e in self.entries:
            out[e.status] = out.get(e.status, 0) + 1
        return out

    @property
    def skipped(self) -> list[ImportEntry]:
        return [e for e in self.entries if e.status == "skipped"]

    def render_text(self) -> str:
        c = self.counts()
        lines = [
            "STAR*NET import report",
            f"  lines accounted: {len(self.entries)} "
            f"(imported {c.get('imported', 0)}, converted {c.get('converted', 0)}, "
            f"skipped {c.get('skipped', 0)})",
        ]
        for e in self.entries:
            if e.status != "imported":
                lines.append(f"  line {e.line_no}: [{e.status}] {e.raw.strip()}"
                             + (f" — {e.note}" if e.note else ""))
        return "\n".join(lines) + "\n"


class _Defaults:
    def __init__(self) -> None:
        self.dist_abs: float | None = None          # absolute sigma
        self.dist_const: float | None = None        # ppm-form constant
        self.dist_ppm: float | None = None          # ppm-form ppm part
        self.angle_arcsec: float | None = None
        self.level: float | None = None

    def dist_sigma(self, dist: float) -> tuple[float, str]:
        if self.dist_const is not None:
            ppm = self.dist_ppm or 0.0
            return self.dist_const + ppm * 1e-6 * dist, "file default (const + ppm)"
        if self.dist_abs is not None:
            return self.dist_abs, "file default"
        return DEFAULT_DIST_SIGMA, "NetAdjust default (no precision stated)"

    def angle_sigma(self) -> tuple[float, str]:
        if self.angle_arcsec is not None:
            return self.angle_arcsec * RAD_PER_ARCSEC, "file default"
        return DEFAULT_ANGLE_SIGMA_ARCSEC * RAD_PER_ARCSEC, "NetAdjust default (no precision stated)"

    def level_sigma(self) -> tuple[float, str]:
        if self.level is not None:
            return self.level, "file default"
        return DEFAULT_LEVEL_SIGMA, "NetAdjust default (no precision stated)"


def _num(tok: str) -> tuple[float, bool]:
    """Parse a float token, reporting whether a fixed marker was attached."""
    fixed = False
    t = tok.strip()
    while t and t[-1] in ("!", "*"):
        fixed = True
        t = t[:-1]
    return float(t), fixed


def _parse_angle_value(tok: str, mode: str) -> float:
    if mode == "DD":
        return math.radians(float(tok))
    return parse_angle(tok)


def _parse_bearing(tok: str, mode: str) -> float:
    """Return an azimuth in radians from a DMS/decimal azimuth or a
    quadrant bearing such as N45-30-00E (Decision D3)."""
    m = _QUADRANT_RE.match(tok.strip())
    if not m:
        return _parse_angle_value(tok, mode)
    ns, ang, ew = m.group(1).upper(), m.group(2), m.group(3).upper()
    a = _parse_angle_value(ang, mode)
    if ns == "N" and ew == "E":
        az = a
    elif ns == "S" and ew == "E":
        az = math.pi - a
    elif ns == "S" and ew == "W":
        az = math.pi + a
    else:  # N ... W
        az = 2.0 * math.pi - a
    return az


def load_starnet(path: str | Path) -> tuple[Project, ImportReport]:
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    return parse_starnet(text, name=path.stem)


def parse_starnet(text: str, name: str = "STAR*NET import") -> tuple[Project, ImportReport]:
    proj = Project(name=name, units="m")
    report = ImportReport()
    defaults = _Defaults()
    order = "NE"
    point_order = "FAT"  # .ORDER point order; FROMATTO is the default
    angle_mode = "DMS"
    setup_seq: dict[str, int] = {}
    last_m_at: str | None = None
    current_setup: str | None = None
    pending_gps: dict | None = None  # a G line waiting for its G2 covariance

    def flush_gps() -> None:
        nonlocal pending_gps
        if pending_gps is not None:
            report.add(pending_gps["line_no"], pending_gps["raw"], "skipped",
                       "GPS vector without covariance data — unimportable "
                       "(Decision D4: no covariance is invented)")
            pending_gps = None

    line_notes: list[str] = []

    def ensure_point(pid: str, line_no: int, raw: str) -> Point:
        if pid not in proj.points:
            proj.points[pid] = Point(id=pid, e=0.0, n=0.0, h=None)
            line_notes.append(
                f"point {pid} first seen in an observation; created with "
                "zero approximations (supply a C line for real values)")
        return proj.points[pid]

    def add_obs(status: str, note: str = "") -> None:
        parts = line_notes + ([note] if note else [])
        report.add(line_no, raw, status, "; ".join(parts))

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        raw = raw_line.rstrip("\n")
        line = raw.strip()
        if not line:
            # A blank line ends a direction set (STAR*NET convention).
            last_m_at = None
            flush_gps()
            continue
        line_notes = []
        if line.startswith("#"):
            report.add(line_no, raw, "skipped", "comment line")
            last_m_at = None
            flush_gps()
            continue

        # Descriptor after '&' carries no data.
        code_part = line.split("&", 1)[0].strip()
        if not code_part:
            report.add(line_no, raw, "skipped", "descriptor-only line")
            continue

        # ---- inline commands -------------------------------------------
        if code_part.startswith("."):
            flush_gps()
            tokens = code_part[1:].split()
            if not tokens:
                report.add(line_no, raw, "skipped", "empty inline command")
                continue
            cmd = tokens[0].upper()
            args = tokens[1:]
            if cmd == "UNITS" and args:
                u = args[0].upper()
                if u.startswith("METER") or u in ("M", "METRES"):
                    proj.units = "m"
                    report.add(line_no, raw, "converted", "units set to metres")
                elif u.startswith("FEET") or u in ("FT", "USFEET", "FOOT"):
                    proj.units = "ft"
                    report.add(line_no, raw, "converted", "units set to feet")
                else:
                    report.add(line_no, raw, "skipped", f"unsupported units value {args[0]!r}")
            elif cmd == "ORDER" and args:
                # .ORDER carries two independent settings (MicroSurvey
                # Import Guide): the coordinate order NE/EN and the
                # measurement-record point order ATFROMTO/FROMATTO;
                # either or both may appear on one line.
                applied = []
                unknown = []
                for tok in args:
                    t = tok.upper()
                    if t in ("NE", "EN"):
                        order = t
                        applied.append(f"coordinate order {t}")
                    elif t == "ATFROMTO":
                        point_order = "ATF"
                        applied.append("point order AtFromTo")
                    elif t == "FROMATTO":
                        point_order = "FAT"
                        applied.append("point order FromAtTo")
                    else:
                        unknown.append(tok)
                if applied:
                    note = "; ".join(applied)
                    if unknown:
                        note += f"; ignored unrecognised token(s): {', '.join(unknown)}"
                    report.add(line_no, raw, "converted", note)
                else:
                    report.add(line_no, raw, "skipped",
                               f"unsupported .ORDER value {args[0]!r}")
            elif cmd == "ANGLES" and args:
                m = args[0].upper()
                if m in ("DMS", "DD"):
                    angle_mode = m
                    report.add(line_no, raw, "converted", f"angle input mode set to {m}")
                else:
                    report.add(line_no, raw, "skipped", f"unsupported .ANGLES value {args[0]!r}")
            elif cmd in ("INSTRUMENT", "INST"):
                nums = []
                for t in args[1:]:
                    try:
                        nums.append(float(t))
                    except ValueError:
                        break
                if len(nums) >= 1:
                    defaults.angle_arcsec = nums[0]
                    note = f"instrument {args[0] if args else '?'}: default angle sigma {nums[0]} arcsec"
                    if len(nums) >= 3:
                        defaults.dist_const, defaults.dist_ppm = nums[1], nums[2]
                        defaults.dist_abs = None
                        note += f"; distance sigma {nums[1]} + {nums[2]} ppm"
                    elif len(nums) == 2:
                        defaults.dist_abs = nums[1]
                        defaults.dist_const = defaults.dist_ppm = None
                        note += f"; distance sigma {nums[1]}"
                    report.add(line_no, raw, "converted", note)
                else:
                    report.add(line_no, raw, "skipped",
                               "instrument record without numeric standard errors")
            elif cmd == "DELTA":
                report.add(line_no, raw, "converted",
                           ".DELTA accepted; no effect (engine uses absolute coordinates)")
            elif cmd in ("2D", "3D", "LOCAL", "GPS", "DATUM", "MODE"):
                report.add(line_no, raw, "skipped",
                           f".{cmd} is a STAR*NET project setting with no NetAdjust meaning")
            else:
                report.add(line_no, raw, "skipped", f"unsupported inline command .{cmd}")
            last_m_at = None
            continue

        # ---- data lines --------------------------------------------------
        tokens = code_part.split()
        code = tokens[0].upper()
        rest = tokens[1:]
        if code != "G2":
            flush_gps()

        def bad(note: str) -> None:
            nonlocal last_m_at
            last_m_at = None
            report.add(line_no, raw, "skipped", note)

        try:
            if code == "C":
                if len(rest) < 3:
                    bad("coordinate line needs: C pt coord1 coord2 [elev] [!]")
                    continue
                pid = rest[0]
                v1, f1 = _num(rest[1])
                v2, f2 = _num(rest[2])
                fixed = f1 or f2
                elev = None
                if len(rest) >= 4:
                    if rest[3] in ("!", "*"):
                        fixed = True
                    else:
                        elev, f3 = _num(rest[3])
                        fixed = fixed or f3
                if len(rest) >= 5 and rest[4] in ("!", "*"):
                    fixed = True
                n_val, e_val = (v1, v2) if order == "NE" else (v2, v1)
                pt = proj.points.get(pid)
                notes = []
                if pt is None:
                    pt = Point(id=pid, e=e_val, n=n_val)
                    proj.points[pid] = pt
                else:
                    pt.e, pt.n = e_val, n_val
                    notes.append("coordinates updated by a later C line")
                if elev is not None:
                    pt.h = elev
                if fixed:
                    pt.fixed_e = pt.fixed_n = True
                    if elev is not None:
                        pt.fixed_h = True
                    notes.append("coordinates held fixed")
                status = "converted" if notes else "imported"
                report.add(line_no, raw, status, "; ".join(notes))
            elif code == "E":
                if len(rest) < 2:
                    bad("elevation line needs: E pt elev [!]")
                    continue
                pid = rest[0]
                elev, fx = _num(rest[1])
                if len(rest) >= 3 and rest[2] in ("!", "*"):
                    fx = True
                pt = ensure_point(pid, line_no, raw)
                pt.h = elev
                if fx:
                    pt.fixed_h = True
                add_obs("converted" if fx or line_notes else "imported",
                        "height held fixed" if fx else "")
            elif code in ("D", "A", "B", "L", "HD", "M"):
                if not rest:
                    bad(f"{code} line without a station set")
                    continue
                stations = rest[0].split("-")
                values = rest[1:]
                if code == "D":
                    if len(stations) != 2 or not values:
                        bad("distance line needs: D frm-to dist [se]")
                        continue
                    frm, to = stations
                    ensure_point(frm, line_no, raw)
                    ensure_point(to, line_no, raw)
                    dist = float(values[0])
                    if len(values) >= 2:
                        sigma = float(values[1])
                        proj.observations.append(DistanceObs(frm, to, dist, sigma))
                        add_obs("converted" if line_notes else "imported")
                    else:
                        sigma, why = defaults.dist_sigma(dist)
                        proj.observations.append(DistanceObs(frm, to, dist, sigma))
                        add_obs("converted",
                                f"distance sigma {sigma:.5f} from {why}")
                elif code == "A":
                    if len(stations) != 3 or not values:
                        bad("angle line needs: A bs-at-fs angle [se]")
                        continue
                    if point_order == "ATF":
                        # .ORDER ATFROMTO: stations are at-from-to.
                        at, bs, fs = stations
                        line_notes.append(
                            "station order AtFromTo (.ORDER) applied")
                    else:
                        bs, at, fs = stations
                    for pid in (bs, at, fs):
                        ensure_point(pid, line_no, raw)
                    ang = _parse_angle_value(values[0], angle_mode)
                    if len(values) >= 2:
                        sigma = float(values[1]) * RAD_PER_ARCSEC
                        proj.observations.append(AngleObs(at, bs, fs, ang, sigma))
                        add_obs("converted" if line_notes else "imported")
                    else:
                        sigma, why = defaults.angle_sigma()
                        proj.observations.append(AngleObs(at, bs, fs, ang, sigma))
                        add_obs("converted",
                                f"angle sigma {sigma / RAD_PER_ARCSEC:.2f} arcsec from {why}")
                elif code == "B":
                    if len(stations) != 2 or not values:
                        bad("bearing line needs: B frm-to bearing [se]")
                        continue
                    frm, to = stations
                    ensure_point(frm, line_no, raw)
                    ensure_point(to, line_no, raw)
                    az = _parse_bearing(values[0], angle_mode)
                    quad = bool(_QUADRANT_RE.match(values[0].strip()))
                    if len(values) >= 2:
                        sigma = float(values[1]) * RAD_PER_ARCSEC
                        status = "converted" if quad else "imported"
                        note = "quadrant bearing converted to azimuth" if quad else ""
                        proj.observations.append(AzimuthObs(frm, to, az, sigma))
                        add_obs("converted" if (quad or line_notes) else "imported", note)
                    else:
                        sigma, why = defaults.angle_sigma()
                        proj.observations.append(AzimuthObs(frm, to, az, sigma))
                        note = f"bearing sigma {sigma / RAD_PER_ARCSEC:.2f} arcsec from {why}"
                        if quad:
                            note = "quadrant bearing converted to azimuth; " + note
                        add_obs("converted", note)
                elif code in ("L", "HD"):
                    if len(stations) != 2 or not values:
                        bad("level line needs: L frm-to dh [weight]")
                        continue
                    frm, to = stations
                    p_f = ensure_point(frm, line_no, raw)
                    p_t = ensure_point(to, line_no, raw)
                    if p_f.h is None:
                        p_f.h = 0.0
                    if p_t.h is None:
                        p_t.h = 0.0
                    dh = float(values[0])
                    if len(values) >= 2:
                        # Vendor semantics (MicroSurvey Import Guide,
                        # leveling): the third field is the weighting
                        # value — distance between the benchmarks or
                        # number of turns — NOT a standard error.
                        w = float(values[1])
                        if w > 0:
                            sigma = DEFAULT_LEVEL_SIGMA * math.sqrt(w)
                            proj.observations.append(
                                HeightDiffObs(frm, to, dh, sigma))
                            add_obs(
                                "converted",
                                f"third field {w:g} is the STAR*NET level "
                                f"weighting value (distance or turns), not "
                                f"a standard error; sigma = "
                                f"{DEFAULT_LEVEL_SIGMA} * sqrt({w:g}) = "
                                f"{sigma:.5f} (documented level model)")
                        else:
                            sigma, why = defaults.level_sigma()
                            proj.observations.append(
                                HeightDiffObs(frm, to, dh, sigma))
                            add_obs(
                                "converted",
                                f"non-positive weighting value ignored; "
                                f"level sigma {sigma:.5f} from {why}")
                    else:
                        sigma, why = defaults.level_sigma()
                        proj.observations.append(HeightDiffObs(frm, to, dh, sigma))
                        add_obs("converted",
                                f"level sigma {sigma:.5f} from {why}")
                else:  # M — direction
                    if len(stations) != 2 or not values:
                        bad("direction line needs: M at-to dir [se]")
                        continue
                    at, to = stations
                    ensure_point(at, line_no, raw)
                    ensure_point(to, line_no, raw)
                    if last_m_at != at:
                        setup_seq[at] = setup_seq.get(at, 0) + 1
                        current_setup = f"SN-{at}-{setup_seq[at]}"
                    last_m_at = at
                    dval = _parse_angle_value(values[0], angle_mode)
                    if len(values) >= 2:
                        sigma = float(values[1]) * RAD_PER_ARCSEC
                        proj.observations.append(
                            DirectionObs(at, to, dval, sigma, setup=current_setup))
                        add_obs("converted" if line_notes else "imported",
                                f"setup {current_setup}")
                    else:
                        sigma, why = defaults.angle_sigma()
                        proj.observations.append(
                            DirectionObs(at, to, dval, sigma, setup=current_setup))
                        add_obs("converted",
                                f"setup {current_setup}; direction sigma "
                                f"{sigma / RAD_PER_ARCSEC:.2f} arcsec from {why}")
                    continue  # keep last_m_at for grouping
            elif code == "G":
                if len(rest) < 1 or len(rest[0].split("-")) != 2 or len(rest) < 4:
                    bad("GPS vector line needs: G frm-to dE dN dH "
                        "(followed by a G2 covariance line)")
                    continue
                frm, to = rest[0].split("-")
                ensure_point(frm, line_no, raw)
                ensure_point(to, line_no, raw)
                pending_gps = {
                    "line_no": line_no, "raw": raw, "frm": frm, "to": to,
                    "d_e": float(rest[1]), "d_n": float(rest[2]), "d_h": float(rest[3]),
                }
                # Entry is added when the G2 line arrives (or as skipped
                # by flush_gps if none does).
            elif code == "G2":
                if pending_gps is None:
                    bad("G2 covariance line without a preceding G vector line")
                    continue
                if len(rest) < 6:
                    bad("G2 line needs 6 covariance terms: ee en eh nn nh hh")
                    flush_gps()
                    continue
                cov = tuple(float(x) for x in rest[:6])
                g = pending_gps
                pending_gps = None
                proj.observations.append(
                    GpsVectorObs(g["frm"], g["to"], g["d_e"], g["d_n"], g["d_h"], cov))
                report.add(g["line_no"], g["raw"], "imported",
                           "GPS vector; covariance from the following G2 line")
                report.add(line_no, raw, "converted",
                           f"covariance for the GPS vector on line {g['line_no']}")
            elif code in KNOWN_UNSUPPORTED:
                bad(KNOWN_UNSUPPORTED[code])
            else:
                bad(f"unrecognised record type {code!r}")
        except (ValueError, IndexError) as exc:
            bad(f"could not parse: {exc}")
        last_m_at = None if code != "M" else last_m_at

    flush_gps()
    return proj, report
