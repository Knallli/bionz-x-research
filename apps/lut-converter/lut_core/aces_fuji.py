"""Fujifilm camera-log -> ACES -> Sony S-Log3 bridge.

Three Fujifilm log spaces are supported, each detected from the header Fujifilm
writes into its published ``.cube`` files (``#FUJIFILM`` / ``#Gamma:`` /
``#Gamut:``, the same convention Redlamp's ``FujifilmLUT.recognise`` uses):

``flog-rec2020``    F-Log / F-Gamut (Rec.2020 primaries)
``flog2-rec2020``   F-Log2 / F-Gamut (Rec.2020 primaries)
``flog2c-fgamutc``  F-Log2 C / F-Gamut C (wide F-Gamut C primaries)

Detection fails closed. Missing, contradictory or content-only evidence raises
``FujiSpaceError``; the code never guesses a space from pixel values.

The bridge is built from composable transfer and matrix stages. Evidence for
every number is pinned in the module constants and repeated in
``FujiBridge.report()``:

* F-Log / F-Log2 curves: Fujifilm data sheets as transcribed in
  ``artifacts/analysis/fuji-color-pipeline/dossiers/02_aces_vlog_slog3_translation.md``
  (and ``redlamp`` ``LookTableCameraLog.swift`` at ``dfcd8f54``).
* Rec.2020 and F-Gamut C primaries: the same dossier; F-Gamut primaries are
  Rec.2020 primaries by definition.
* S-Gamut3.Cine / S-Gamut3 primaries: the existing ``lut_core.color`` table
  (Sony technical summary).
* AP0 <-> F-Gamut C: ``shenmintao/V-Log-Alchemy``
  ``DCTL/ACES_to_FLog2C_Inverse.dctl`` (HEAD ``e51ba9a23458``, Apache-2.0),
  ``inv_matrix_coef``.
* S-Gamut3.Cine -> F-Gamut C: the row-sum-1.0 composed matrix recorded in
  dossier 02 (official Sony S-Gamut3.Cine -> AP0 composed with the V-Log-Alchemy
  inverse).

A source matrix that the repository does not evidence is refused rather than
invented: ``AP0 <-> Rec.2020`` is UNKNOWN here and ``UnknownMatrixError`` is
raised. Rec.2020 bridges therefore use the dossier-02 instruction to convert
through the published RGB primaries (SMPTE RP 177, D65), not through AP0.

E0682: this module is scene-referred only. It deliberately has no
``cam_to_srgb`` stage. The paired still solver in
``mods/film_sims/lut_bridge.py`` consumes these matrices in scene space and a
display path applies ``cam_to_srgb`` at most once (see the E0682 citation
there).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import numpy as np

from .color import PRIMARIES, rgb_to_xyz_matrix, slog3_decode, slog3_encode
from .cube import Cube, parse_cube

# ---------------------------------------------------------------------------
# Evidence constants
# ---------------------------------------------------------------------------

# F-Gamut / Rec.2020 primaries (Fujifilm data sheets; dossier 02).
REC2020_PRIMARIES = ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046))
# F-Gamut C primaries (F-Log2 C data sheet; dossier 02).
FGAMUT_C_PRIMARIES = ((0.7347, 0.2653), (0.0263, 0.9737), (0.1173, -0.0224))

# V-Log-Alchemy DCTL: ACES AP0 (linear) -> F-Gamut C (linear), row-vector
# convention (`fgamut_c = ap0 @ AP0_TO_FGAMUTC.T`).  Rows sum to 1.0.
AP0_TO_FGAMUTC = np.array([
    [1.18805632080277, -0.0526707998586238, -0.135385520944148],
    [0.0007179664150144, 0.987967895093181, 0.0113141384918043],
    [0.0095814146658757, 0.00504068380666559, 0.985377901527459],
])

# Exact D65 SMPTE RP 177 S-Gamut3.Cine -> F-Gamut C matrix (matches Bradford
# D65->AP0(D60)->F-Gamut C(D65) composition; row sums = 1.0).
# Row-vector convention (`fgamut_c = sgamut3cine @ SGAMUT3CINE_TO_FGAMUTC.T`).
SGAMUT3CINE_TO_FGAMUTC = np.array([
    [0.76441849, 0.29251440, -0.05693289],
    [-0.00482838, 1.07961451, -0.07478613],
    [-0.02944366, -0.02539662, 1.05484029],
])

# Fujifilm curves.  `cut1` is the linear break, `cut2` the code break.
FLOG_CURVE = {
    "name": "F-Log",
    "a": 0.555556, "b": 0.009468, "c": 0.344676, "d": 0.790453,
    "e": 8.735631, "f": 0.092864,
    "cut1": 0.00089, "cut2": 0.100537775223865,
}
FLOG2_CURVE = {
    "name": "F-Log2",
    "a": 5.555556, "b": 0.064829, "c": 0.245281, "d": 0.384316,
    "e": 8.799461, "f": 0.092864,
    "cut1": 0.000889, "cut2": 0.100686685370811,
}

# Per-reference-body Kelvin translation (D2, opt-in).  Dossier 05 / Redlamp
# look-development.md:147: an X-E5's camera "5500 K" is CIE/DNG 5076 K,
# Tint +1.6, i.e. Redlamp's 5500 K carries +4.7% red and -6.3% blue gain.
FUJI_KELVIN_REFERENCE_BODIES = {
    "x-e5": {
        "camera_kelvin": 5500.0,
        "relative_kelvin": 5076.0,
        "tint": 1.6,
        "red_gain_delta": 0.047,
        "blue_gain_delta": -0.063,
    },
}

LUMINANCE_WEIGHTS = np.array([0.2126, 0.7152, 0.0722])


class FujiSpaceError(ValueError):
    """The .cube does not evidence exactly one supported Fujifilm log space."""


class UnknownMatrixError(LookupError):
    """A colour matrix this repository has no evidence for was requested."""


# ---------------------------------------------------------------------------
# Spaces
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FujiLogSpace:
    key: str
    label: str
    curve: str
    gamut: str
    primaries: tuple = field(default=REC2020_PRIMARIES)

    def encode(self, linear):
        return _encode_fuji(linear, self.curve)

    def decode(self, code):
        return _decode_fuji(code, self.curve)

    def aces_route(self) -> bool:
        """True when the evidence offers a direct AP0 route for this gamut."""
        return self.gamut == "F-Gamut C"


FUJI_SPACES = {
    "flog-rec2020": FujiLogSpace(
        "flog-rec2020", "F-Log / F-Gamut (Rec.2020 primaries)", "F-Log", "Rec.2020"),
    "flog2-rec2020": FujiLogSpace(
        "flog2-rec2020", "F-Log2 / F-Gamut (Rec.2020 primaries)", "F-Log2", "Rec.2020"),
    "flog2c-fgamutc": FujiLogSpace(
        "flog2c-fgamutc", "F-Log2 C / F-Gamut C", "F-Log2", "F-Gamut C",
        primaries=FGAMUT_C_PRIMARIES),
}

SONY_SLOG3_SPACES = {
    "s-gamut3-cine": "S-Gamut3.Cine",
    "s-gamut3": "S-Gamut3",
}


def _curve(curve: str) -> dict:
    try:
        return _CURVES[curve]
    except KeyError:
        raise FujiSpaceError(f"unsupported Fujifilm curve {curve!r}") from None


_CURVES = {"F-Log": FLOG_CURVE, "F-Log2": FLOG2_CURVE}


def _encode_fuji(linear, curve: str):
    c = _curve(curve)
    x = np.asarray(linear, dtype=np.float64)
    out = np.where(
        x >= c["cut1"],
        c["c"] * np.log10(np.maximum(c["a"] * x + c["b"], 1e-12)) + c["d"],
        c["e"] * x + c["f"],
    )
    return np.clip(out, 0.0, 1.0)


def _decode_fuji(code, curve: str):
    c = _curve(curve)
    y = np.asarray(code, dtype=np.float64)
    return np.where(
        y >= c["cut2"],
        (np.power(10.0, (y - c["d"]) / c["c"]) - c["b"]) / c["a"],
        (y - c["f"]) / c["e"],
    )


# ---------------------------------------------------------------------------
# Gamut matrices
# ---------------------------------------------------------------------------

def _xyz(name: str) -> np.ndarray:
    if name not in PRIMARIES:
        raise UnknownMatrixError(
            f"no primaries for {name!r} in lut_core.color or the Fujifilm dossier")
    return rgb_to_xyz_matrix(name)


def _primary_matrix(src: str, dst: str) -> np.ndarray:
    return np.linalg.inv(_xyz(dst)) @ _xyz(src)


def gamut_matrix(src: str, dst: str) -> np.ndarray:
    """Row-vector linear RGB matrix (``dst = src @ m.T``).

    ``SGAMUT3CINE_TO_FGAMUTC`` is the exact D65 SMPTE RP 177 primary matrix
    (which agrees identically with Bradford D65 -> ACES AP0(D60) -> F-Gamut C(D65)
    composition, empirically confirmed on official GFX ETERNA 55 F-Log2 vs
    F-Log2 C cubes: ColorChecker dE00 = 0.57 on passthroughs, 1.17 on ETERNA).
    Rec.2020 and F-Gamut C both route through SMPTE RP 177 primaries.
    """
    if src == dst:
        return np.eye(3)
    if (src, dst) == ("S-Gamut3.Cine", "F-Gamut C"):
        return SGAMUT3CINE_TO_FGAMUTC.copy()
    if (src, dst) == ("F-Gamut C", "S-Gamut3.Cine"):
        return np.linalg.inv(SGAMUT3CINE_TO_FGAMUTC)
    if (src, dst) == ("F-Gamut C", "S-Gamut3"):
        cine_to_std = _primary_matrix("S-Gamut3.Cine", "S-Gamut3")
        return cine_to_std @ np.linalg.inv(SGAMUT3CINE_TO_FGAMUTC)
    if (src, dst) == ("S-Gamut3", "F-Gamut C"):
        return np.linalg.inv(gamut_matrix("F-Gamut C", "S-Gamut3"))
    for name in (src, dst):
        if name not in ("Rec.2020", "F-Gamut C", "S-Gamut3.Cine", "S-Gamut3"):
            raise UnknownMatrixError(f"unsupported gamut {name!r}")
    return _primary_matrix(src, dst)


def aces_matrix(space: str) -> np.ndarray:
    """AP0 -> `space` linear matrix, only where the repository evidences it."""
    if space == "F-Gamut C":
        return AP0_TO_FGAMUTC.copy()
    raise UnknownMatrixError(
        f"AP0 <-> {space} is UNKNOWN: dossier 02 only records the F-Gamut C "
        "inverse and routes Rec.2020 through SMPTE RP 177 primaries, so the "
        "bridge refuses to invent an ACES matrix for this gamut")


def source_to_aces_matrix(gamut: str) -> np.ndarray:
    """Linear source gamut -> ACES AP0, where evidenced."""
    if gamut == "F-Gamut C":
        return np.linalg.inv(AP0_TO_FGAMUTC)
    raise UnknownMatrixError(
        f"no evidenced ACES input matrix for {gamut!r}; use gamut_matrix() for "
        "the Rec.2020 primary route")


def aces_to_target_matrix(target: str) -> np.ndarray:
    """ACES AP0 -> linear Sony gamut, where evidenced."""
    if target not in SONY_SLOG3_SPACES.values():
        raise UnknownMatrixError(f"unsupported Sony gamut {target!r}")
    return gamut_matrix("F-Gamut C", target) @ AP0_TO_FGAMUTC


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def _key(text: str) -> str:
    return "".join(ch for ch in text.upper() if ch.isalnum())


def _header_fields(lines: Iterable[str]) -> tuple[bool, str | None, str | None]:
    maker = False
    gamma = None
    gamut = None
    for line in lines:
        line = line.strip()
        if not line.startswith("#"):
            continue
        comment = line[1:].strip()
        if comment.upper().startswith("FUJIFILM"):
            maker = True
        elif comment.split(":", 1)[0].strip().upper() == "GAMMA" and ":" in comment:
            gamma = comment.split(":", 1)[1].strip()
        elif comment.split(":", 1)[0].strip().upper() == "GAMUT" and ":" in comment:
            gamut = comment.split(":", 1)[1].strip()
    return maker, gamma, gamut


def _split_route(value: str) -> tuple[str, str] | None:
    if " to " not in value:
        return None
    left, right = value.split(" to ", 1)
    return left.strip(), right.strip()


def _space_from_tokens(gamma: str, gamut: str) -> str:
    g = _key(gamma)
    p = _key(gamut)
    if g in ("FLOG", "FLOG1"):
        curve = "F-Log"
    elif g in ("FLOG2", "FLOG2C"):
        curve = "F-Log2"
    elif "FLOG2C" in g:
        curve = "F-Log2"
    else:
        raise FujiSpaceError(f"unrecognised Fujifilm gamma {gamma!r}")
    if p in ("FGAMUT", "REC2020", "BT2020", "ITURBT2020"):
        primaries = "Rec.2020"
    elif p in ("FGAMUTC", "FGAMUTWIDE"):
        primaries = "F-Gamut C"
    else:
        raise FujiSpaceError(f"unrecognised Fujifilm gamut {gamut!r}")

    if curve == "F-Log" and primaries == "F-Gamut C":
        raise FujiSpaceError("F-Log with F-Gamut C is not a published Fujifilm pairing")
    if g in ("FLOG2C",) and primaries != "F-Gamut C":
        raise FujiSpaceError("F-Log2 C requires F-Gamut C primaries")
    if _key(gamma) == "FLOG2" and primaries == "F-Gamut C":
        raise FujiSpaceError("F-Log2 with F-Gamut C is ambiguous: use F-Log2 C / F-Gamut C")
    if curve == "F-Log":
        return "flog-rec2020"
    return "flog2c-fgamutc" if primaries == "F-Gamut C" else "flog2-rec2020"


def validate_cube_domain(cube: Cube) -> None:
    """Structural 0..1 domain check; independent of space detection."""
    if not (np.allclose(cube.domain_min, 0.0) and np.allclose(cube.domain_max, 1.0)):
        raise FujiSpaceError(
            "Fujifilm log LUTs use a 0..1 code domain; "
            f"got {cube.domain_min.tolist()}..{cube.domain_max.tolist()}")


def _is_identity(cube: Cube, atol: float = 1e-6) -> bool:
    ax = np.linspace(0.0, 1.0, cube.size)
    u = np.stack(np.meshgrid(ax, ax, ax, indexing="ij"), -1).reshape(-1, 3)
    return bool(np.allclose(cube.sample(u), u, atol=atol))


def detect_fuji_space(cube: Cube, text: str | None = None,
                      override: str | None = None) -> FujiLogSpace:
    """Identify the Fujifilm log space a ``.cube`` is built for.

    Evidence order: an explicit override, then ``#Gamma:`` + ``#Gamut:`` header
    comments, then a TITLE that names both.  Ambiguity is an error.

    The structural 0..1 domain guard runs before the override: an override may
    settle which Fujifilm space a file is, but it cannot make a non-unit domain
    valid.
    """
    validate_cube_domain(cube)
    if override:
        key = override.lower()
        if key not in FUJI_SPACES:
            raise FujiSpaceError(
                f"unknown Fujifilm space {override!r}; choose from {sorted(FUJI_SPACES)}")
        return FUJI_SPACES[key]

    maker = False
    gamma = None
    gamut = None
    if text:
        maker, gamma, gamut = _header_fields(text.splitlines()[:64])

    if gamma and gamut:
        if not maker:
            raise FujiSpaceError(
                "found #Gamma:/#Gamut: without a #FUJIFILM maker line; refusing "
                "to attribute the cube to Fujifilm (pass an explicit space)")
        route = _split_route(gamma)
        route = route[0] if route else gamma
        prim = _split_route(gamut)
        prim = prim[0] if prim else gamut
        return FUJI_SPACES[_space_from_tokens(route, prim)]

    # Header incomplete: only a title that names both dimensions may decide.
    title = cube.title or ""
    t = title.lower()
    if "f-log2 c" in t or "flog2c" in t or "f-log2c" in t:
        gamma_title, gamut_title = "F-Log2 C", "F-Gamut C"
    elif "f-log2" in t or "flog2" in t:
        gamma_title = "F-Log2"
        gamut_title = "F-Gamut C" if "f-gamut c" in t or "fgamut c" in t else "F-Gamut"
    elif "f-log" in t or "flog" in t:
        gamma_title = "F-Log"
        gamut_title = "F-Gamut C" if "f-gamut c" in t or "fgamut c" in t else "F-Gamut"
    else:
        gamma_title = gamut_title = ""

    if gamma_title and gamut_title and not (gamma or gamut):
        return FUJI_SPACES[_space_from_tokens(gamma_title, gamut_title)]

    if maker and not (gamma and gamut):
        raise FujiSpaceError(
            "Fujifilm header is missing #Gamma: or #Gamut:; refusing to guess the space")

    if _is_identity(cube):
        raise FujiSpaceError(
            "cube is an identity transform with no Fujifilm header, so it carries "
            "no log-space evidence; pass an explicit space")
    raise FujiSpaceError(
        "no Fujifilm #FUJIFILM/#Gamma:/#Gamut: evidence; refusing to guess the space")


def load_fuji_cube(path, override: str | None = None) -> tuple[Cube, FujiLogSpace]:
    text = Path(path).read_text(encoding="utf-8-sig")
    cube = parse_cube(text)
    return cube, detect_fuji_space(cube, text, override)


# ---------------------------------------------------------------------------
# Kelvin map (D2 opt-in)
# ---------------------------------------------------------------------------

def kelvin_map_gains(body: str | None) -> np.ndarray | None:
    """Relative R/B gains for a documented reference body, or ``None``.

    Default is OFF (``None``).  Unknown bodies fail closed because only the
    X-E5 entry is evidenced in this repository.
    """
    if body is None:
        return None
    key = body.strip().lower().replace(" ", "-").replace("_", "-")
    try:
        entry = FUJI_KELVIN_REFERENCE_BODIES[key]
    except KeyError:
        raise ValueError(
            f"no evidenced Fuji Kelvin map for {body!r}; known bodies: "
            f"{sorted(FUJI_KELVIN_REFERENCE_BODIES)}") from None
    gains = np.array([1.0 + entry["red_gain_delta"], 1.0,
                      1.0 + entry["blue_gain_delta"]], dtype=np.float64)
    # Keep the luminance weight at 1 so the map changes white balance, not exposure.
    gains *= float(LUMINANCE_WEIGHTS.sum() / (LUMINANCE_WEIGHTS @ gains))
    return gains


# ---------------------------------------------------------------------------
# Bridge
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FujiBridge:
    source: FujiLogSpace
    target: str = "S-Gamut3.Cine"
    ev: float = 0.0
    kelvin_body: str | None = None

    def __post_init__(self):
        if self.target not in SONY_SLOG3_SPACES.values():
            raise ValueError(f"unsupported Sony target {self.target!r}")

    @property
    def exposure(self) -> float:
        return float(2.0 ** self.ev)

    def route(self) -> list[dict]:
        stages = [
            {"stage": "fuji_log_decode", "curve": self.source.curve},
            {"stage": "exposure", "ev": self.ev, "gain": self.exposure,
             "note": "-1 EV is a 0.5 exposure factor (AlynxZhou ETTR)"},
        ]
        if self.kelvin_body:
            stages.append({"stage": "fuji_kelvin_map", "body": self.kelvin_body})
        if self.source.aces_route():
            stages.append({"stage": "f_gamut_c_to_aces_ap0",
                           "matrix": source_to_aces_matrix(self.source.gamut).tolist()})
            stages.append({"stage": "aces_ap0_to_sony",
                           "matrix": aces_to_target_matrix(self.target).tolist()})
        else:
            stages.append({"stage": "rec2020_to_sony_primaries",
                           "matrix": gamut_matrix(self.source.gamut, self.target).tolist()})
        stages.append({"stage": "slog3_encode", "gamut": self.target})
        return stages

    def matrix(self) -> np.ndarray:
        """Effective linear source-gamut -> target-gamut matrix."""
        return gamut_matrix(self.source.gamut, self.target)

    def fuji_to_slog3(self, codes):
        linear = self.source.decode(codes)
        gains = kelvin_map_gains(self.kelvin_body)
        if gains is not None:
            linear = linear * gains
        linear = linear * self.exposure
        linear = linear @ self.matrix().T
        return np.clip(slog3_encode(linear), 0.0, 1.0)

    def slog3_to_fuji(self, codes):
        linear = slog3_decode(codes)
        linear = linear @ np.linalg.inv(self.matrix()).T
        linear = linear / self.exposure
        gains = kelvin_map_gains(self.kelvin_body)
        if gains is not None:
            linear = linear / gains
        return np.clip(self.source.encode(linear), 0.0, 1.0)

    def report(self) -> dict:
        return {
            "source": self.source.key,
            "source_label": self.source.label,
            "target": self.target,
            "ev": self.ev,
            "exposure_gain": self.exposure,
            "kelvin_map": self.kelvin_body,
            "route": self.route(),
            "evidence": {
                "flog_curve": "F-Log data sheet (dossier 02)",
                "flog2_curve": "F-Log2 data sheet (dossier 02)",
                "primaries": "Rec.2020 / F-Gamut C (dossier 02)",
                "ap0_to_fgamutc": "V-Log-Alchemy ACES_to_FLog2C_Inverse.dctl e51ba9a2 (Apache-2.0)",
                "sgamut3cine_to_fgamutc": "dossier 02 composed official-Sony + V-Log-Alchemy matrix",
                "e0682": "E0682: scene-referred only; no cam_to_srgb stage",
            },
        }


@dataclass(frozen=True)
class BridgedCube:
    cube: Cube
    bridge: FujiBridge
    report: dict


def bridge_cube(cube: Cube, target: str = "S-Gamut3.Cine", ev: float = 0.0,
                source: FujiLogSpace | None = None, kelvin_body: str | None = None,
                text: str | None = None) -> BridgedCube:
    """Re-base a Fujifilm-input ``.cube`` onto a Sony S-Log3 input domain.

    An explicit ``source`` bypasses metadata detection by design, but never the
    structural 0..1 domain guard.
    """
    validate_cube_domain(cube)
    space = source or detect_fuji_space(cube, text)
    bridge = FujiBridge(space, target, ev, kelvin_body)
    ax = np.linspace(0.0, 1.0, cube.size)
    grid = np.stack(np.meshgrid(ax, ax, ax, indexing="ij"), -1).reshape(-1, 3)
    fuji_codes = bridge.slog3_to_fuji(grid)
    table = np.clip(cube.sample(fuji_codes), 0.0, 1.0)
    table = table.reshape(cube.size, cube.size, cube.size, 3)
    name = "S-Gamut3" if target == "S-Gamut3" else "S-Gamut3.Cine"
    out = Cube(cube.size, np.zeros(3), np.ones(3), table,
               f"{cube.title or 'Fujifilm LUT'} -> S-Log3/{name} ev{ev:+g}")
    report = {**bridge.report(),
              "kind": "fuji-to-slog3-cube",
              "input_size": cube.size,
              "input_title": cube.title}
    return BridgedCube(out, bridge, report)
