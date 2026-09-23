"""Initial unfolded AFS optical layout and paraxial starting calculations."""

from __future__ import annotations

from dataclasses import dataclass

from .model import AFSParameters


@dataclass(frozen=True)
class OpticalElement:
    order: int
    branch: str
    component: str
    role: str
    effective_focal_length_mm: float | None
    unfolded_spacing_initial_mm: float | None
    basis: str


def initial_optical_layout(p: AFSParameters) -> list[OpticalElement]:
    """Build an unfolded component list.

    ``effective_focal_length_mm`` is optical power (EFL), while
    ``unfolded_spacing_initial_mm`` is an initial axial spacing.  They must not
    be interpreted as the same quantity.  Distances that are not present in the
    supplied documents are explicitly marked as assumptions.  Mirrors have no
    paraxial power and are grouped in the relay fold where only the unfolded
    propagation length matters.
    """

    rows: list[OpticalElement] = []

    def add(
        branch: str,
        component: str,
        role: str,
        focal: float | None,
        distance: float | None,
        basis: str,
    ) -> None:
        rows.append(
            OpticalElement(
                len(rows) + 1, branch, component, role, focal, distance, basis
            )
        )

    add("source A/B", "OSRAM cyan LED A and LED B (485-500 nm)", "time-separated illumination", None, None, "selected component")
    add("source A/B", "aspheric condenser", "collect each LED", 6.0, 6.0, "assumption")
    add("source A/B", "90 mm lens", "form extended source at AF aperture", p.source_extended_lens_focal_length_mm, 40.0, "source focal / assumed spacing")
    add("source merge", "AF prism + A/B turning mirrors", "place A/B on opposite pupil halves", None, 90.0, "source topology / assumed spacing")
    add("source common", "source 60 mm lens", "collimate source illumination into relay", p.source_lens_focal_length_mm, 60.0, "source focal / focal spacing")
    add("source common", "projection grid (28 bars)", "encode 1-D grid", None, 60.0, "source count / focal spacing")
    add("relay common", "relay beam splitter", "inject source; extract wafer return", None, 5.0, "source topology / assumed spacing")
    add("relay common", "movable focus-offset lens", "set servo focus height", p.focus_offset_lens_focal_length_mm, 195.0, "legacy 200 mm name / assumption")
    add("relay common", "M1A-M2A-M3A fold mirrors", "fold relay without optical power", None, 150.0, "source topology / assumed unfolded length")
    add("relay common", "AF doublet", "relay AF pupil and field", p.af_doublet_focal_length_mm, 150.0, "source topology / assumed focal")
    add("objective", "AF beam splitter", "couple AF into ideal objective", None, 100.0, "source topology / assumed spacing")
    add("objective", "ideal thin objective", "f=30 mm, NA=0.4; project grid and collect reflection", p.objective_focal_length_mm, None, "user design input; ideal-lens model")
    add("sample", "wafer", "AF NA 0.4; Z displacement produces parallax shift", None, None, "user design input NA; working distance TBD")
    add("return common", "objective + relay (reverse)", "re-image reflected A/B grids", None, None, "reciprocity")
    add("return split", "50/50 cube beam splitter", "split Focus and Normal powers", None, None, "source")
    add("Focus", "analyzer/return grid", "half-bar-offset grid converts shift to power", None, None, "source")
    add("Focus", "return 60 mm lens", "focus A/B images onto bicell", p.return_lens_focal_length_mm, 60.0, "source focal / focal spacing")
    add("Focus", "Focus AFSB bicell", "measure Fa and Fb", None, 60.0, "source topology / focal spacing")
    add("Normal", "fold mirror", "bypass analyzer grid", None, None, "source topology")
    add("Normal", "normal 60 mm lens", "focus source aperture onto bicell", p.return_lens_focal_length_mm, 60.0, "source focal / focal spacing")
    add("Normal", "Normal AFSB bicell", "measure Na and Nb", None, 60.0, "source topology / focal spacing")
    return rows


def layout_summary(p: AFSParameters) -> dict[str, float]:
    return {
        "wavelength_nm": p.wavelength_nm,
        "objective_pupil_offset_each_channel_mm": p.objective_pupil_offset_mm,
        "objective_pupil_radius_mm": p.objective_pupil_radius_mm,
        "objective_half_angle_deg": p.objective_half_angle_deg,
        "chief_ray_normalized_pupil_radius": p.chief_ray_normalized_pupil_radius,
        "A_to_B_pupil_separation_mm": 2.0 * p.objective_pupil_offset_mm,
        "analyzer_grid_offset_um": p.analyzer_offset_um,
        "grid_shift_per_wafer_defocus_um_per_um": p.shift_per_defocus,
        "nominal_first_NSC_peak_defocus_um": p.nominal_first_peak_defocus_um,
        "nominal_next_zero_defocus_um": p.nominal_next_zero_defocus_um,
    }
