"""Sample/test aircraft: the DESIGN_SPEC.md 1800 mm V-tail pusher.

This is the framework's development fixture — nothing in src/planeopt may assume
its architecture or numbers. Stations are meters aft of the nose tip (spec's
station map / 1000). M0 scope: fixed design only — `geometry()` ignores the design
vector and returns the spec'd airplane; the architecture mapping (design vector ->
geometry) becomes real at M2.

Symbolic-safety rule applies here (types.py docstring): once design variables flow
in, no branching on their values.
"""

from __future__ import annotations

import aerosandbox as asb
import aerosandbox.numpy as np

from planeopt import geometry
from planeopt.reference import wing_reference
from planeopt.types import (
    BatteryConfig,
    ConstructionProfile,
    MotorConfig,
    PointMass,
    PowertrainConfig,
    PropConfig,
)

from lwpla_a1 import (  # construction profiles
    LWPLA_A1,
    LWPLA_A1_FIN,
    LWPLA_A1_TAIL,
    LWPLA_A1_WINGLET,
)

def _mm(v) -> str:
    """Metres as whole millimetres, for the build document and the brief.

    Rounds to `int` rather than formatting with `.0f`, which is the difference
    between a nosecone that runs from "station 0 mm" and one that runs from
    "station -0 mm". The nose tip sits a rounding error behind the datum; a
    builder with a ruler does not have a -0 to measure from.
    """
    return f"{round(float(v) * 1000)} mm"


def _folding_prop_candidates(diameter_max_in: float) -> dict[str, dict]:
    """Every MEASURED, FOLDING table that fits the declared diameter limit.

    Declared as a RULE rather than a list (2026-07-31, M5.3): the shortlist was
    hand-maintained at 8 entries only because each candidate cost a full NLP
    re-solve, and `discrete_screen` removed that cost. The rule is exactly the
    one the hand-list followed:

    - **measured**, because a rigid proxy table times a folding guess charges
      the folding penalty twice — which is also why every derived candidate
      declares `blade_derate = 1.00` (2026-07-29, worth +9.4 min at the same
      nominal prop);
    - **folding**, because a non-folding prop on a belly-landing airframe is a
      prop you break on landing — a build judgement the model cannot see (user,
      2026-07-29);
    - **within the airframe's declared diameter limit**, so the study cannot
      adopt a disc nobody agreed to hang on the nose.

    Keys drop the `uiuc_` source prefix (`ancf_11x6`), so a key still names a
    manufacturer series and a size the way the hand-written ones did.
    """
    from planeopt import propulsion

    out = {}
    for key, meta in propulsion.catalogue().items():
        d_in = meta.get("diameter_in")
        if not (meta.get("measured") and meta.get("folding") and d_in):
            continue
        if d_in > diameter_max_in + 1e-9:
            continue
        out[key.removeprefix("uiuc_")] = {
            "name": meta.get("display_name", key),
            "diameter_in": float(d_in),
            "pitch_in": float(meta["pitch_in"]),
            "proxy_table": key,
            # measured folding data already contains the folding penalty
            "blade_derate": 1.00,
        }
    return dict(sorted(out.items()))


# --- spec numbers (DESIGN_SPEC.md) ---
WING_X_LE = 0.390  # wing root LE station
TAIL_ARM = 0.700  # wing AC -> tail AC

# The frozen v1.2 spec wing, for the dv=None validation fixture ONLY: constant
# 700 mm centre section then three 183.3 mm panels at 3 deg, chords 220 -> 150.
# Written out as literals rather than derived from DV_DEFAULTS because it is
# spec data, not a design vector — the architecture around it has been
# reparameterized three times (v2 panel ratios -> v3 dihedral curve -> v4
# superellipse) and this fixture must reproduce the same M1 numbers through all
# of them (MODEL_DETAILS section 9, validation continuity).
SPEC_WING_PANELS = [(0.350, 0.0), (0.550 / 3, 3.0), (0.550 / 3, 3.0), (0.550 / 3, 3.0)]
SPEC_WING_CHORDS = [0.220, 0.220, 196.667 / 1000, 173.333 / 1000, 0.150]
SPEC_WING_TWISTS = [0.0, 0.0, -2.0 / 3, -4.0 / 3, -2.0]


class VTailSample:
    # v1.7: root-chord cap 245 -> 275 mm (2026-07-31). The name carries the
    # version because it names the run directory: two aircraft with different
    # feasible sets must not answer to the same name, or a comparison across
    # runs silently compares different aeroplanes.
    name = "vtail_sample_v1.7"
    wing_airfoil = "sd7037"  # discrete outer-loop candidate (MODEL_DETAILS 6.3)
    #: Manufacturing cap on PROJECTED (front-view y) span, winglet included.
    #: 2.2 -> 2.0 by user decision 2026-07-24, sixth session.
    #:
    #: **RETAINED at 2.0 m by user decision 2026-08-04, with the price now
    #: MEASURED rather than extrapolated.** `aircraft/vtail_span300/` ran the cap
    #: out to 3.0 m and the curve turned over on its own at **2.497 m interior**
    #: — the first span figure this project has produced that is a property of
    #: the aeroplane rather than of its cap (FINDINGS section 19). What 2.0 m
    #: costs against that optimum:
    #:
    #:   - **~6.3 min** at the incumbent `ancf_11x6` (119.93 against 126.20,
    #:     same configuration, both post-vortex-core-fix)
    #:   - **~8.5 min** at the 12x10 the 2.5 m run adopted (142.09 against
    #:     150.53; the 2.0 figure predates the vortex-core fix by -0.16%, so
    #:     the true gap is nearer 8.7)
    #:
    #: The cap stays because it is a BUILD decision — transport, storage,
    #: hand-launch, print bed — and nothing in this model prices any of that. It
    #: is the same posture as `c_root_max_m` and `prop_diameter_max_in`: declared,
    #: not derived, so raising it is one number and a run rather than a rewrite.
    #:
    #: Two consequences of capping here rather than at the optimum, both of which
    #: an earlier session read the wrong way round:
    #:
    #:   - **The optimum is flat to +-180 mm** (under 1 min across 2.28-2.64 m),
    #:     so the buildability call had real room to spend. 2.0 m is outside that
    #:     flat region, which is exactly why it costs minutes rather than seconds.
    #:   - **A capped span pushes the design into the winglet.** At 2.5 m the
    #:     winglet was retained with `wl_cant` on its 55 deg LOWER bound — the
    #:     optimizer asking for a span extension the projected cap forbids. With
    #:     the cap back at 2.0 m that pressure is stronger, not weaker, so read
    #:     any winglet adoption here as a span request first (FINDINGS 19.3).
    span_cap_m = 2.0
    #: Root-chord cap, metres — a PRINT BED limit, and DECLARED rather than
    #: buried in `design_variables` because it is a build decision the way
    #: `span_cap_m` and `prop_diameter_max_in` are, and because every champion
    #: since M0 has sat exactly on it (2026-07-31: `c_root` = 0.2450 at both
    #: span 2.0 and 1.9). A number the optimizer is always pinned against is a
    #: number that has to be easy to find and easy to change.
    #:
    #: The panel prints standing up — span along Z, so the bed footprint is
    #: chord x thickness and Z height caps the segment LENGTH, not the chord.
    #: Laid out at 45 deg on the Bambu A1's 256 mm square bed a chord c needs
    #: (c + 0.092c)/sqrt(2) per axis, so 245 mm uses 189 mm of 256, 275 mm uses
    #: 212 mm, and the geometric ceiling is ~332 mm. Axis-aligned the limit
    #: would be a flat 256 mm, so the 45 deg rotation is what makes 275 mm
    #: available at all — a yaw on the plate, not a tilt, so the airfoil still
    #: sits flush and `LWPLA_A1` remains the right construction profile.
    #:
    #: 245 -> 275 mm (user decision, 2026-07-31). Worth +0.08 min at the
    #: champion — five seconds — and that is the whole point: the cap was
    #: suspected of strangling the design because `c_root` pinned against it in
    #: every solve that ever converged, and it was not. What it WAS doing is
    #: making three studies unanswerable: `motor_mount = pusher`,
    #: `printed_mass_x1.10` and the 1.7/1.8 m flatness members had failed every
    #: run since M4.8 and all four converge at 275 mm, on the static-margin
    #: floor. SM is normalised by MAC, so a wing denied chord reports its
    #: shortfall as a STABILITY failure (FINDINGS section 15).
    c_root_max_m = 0.275
    winglet = True  # tip winglet as a separate asb.Wing (parametric designs only)
    #: MODEL-VALIDITY ceiling on lift-to-drag — a limit on what this model may be
    #: believed about, not a limit on the aeroplane, and the same posture as
    #: speed_sample's `aspect_ratio_min`. Enforced in the NLP.
    #:
    #: It exists because on 2026-08-01 two solves rode a lifting-line artefact to
    #: an L/D of **889** and sat at the powertrain's idle-power ceiling, and each
    #: one cost a battery (FINDINGS section 18). The artefact itself is fixed
    #: (`aero.LL_VORTEX_CORE_RADIUS`); this refuses the next one up front rather
    #: than after the run, which matters when a battery is 24 solves and only the
    #: champion gets a fine-mesh cross-check.
    #:
    #: 45 is deliberately far above anything this airframe can reach, so it
    #: cannot quietly cap a real design: the 2.0 m champion trims at L/D 25 and
    #: the 2.5 m one at 25.1, and a competition sailplane of twice the span and
    #: a fraction of the wetted area lives around 35-40. **If a solve ever lands
    #: ON this bound, that is the model failing, not the design succeeding** —
    #: it will show up in `active_bounds` and should be read as a defect report.
    lift_to_drag_max = 45.0
    #: MODEL-VALIDITY ceiling on pod fineness (L / d_eq), same idiom as
    #: `lift_to_drag_max` above and enforced in the NLP: **a solve landing ON it
    #: is a defect report, not an optimum.**
    #:
    #: The form factor in use is Hoerner's `FF = 1 + 60/f^3 + f/400`, a function
    #: of fineness ALONE, and it bottoms out at f = 16.38. That minimum is an
    #: artefact of the fit, not a shape anyone should build toward: measured on
    #: the formula (2026-08-05), stretching this pod at fixed volume keeps paying
    #: until f ~ 9, where the FF's fall finally stops beating the sqrt(L) growth
    #: in wetted area. Hoerner puts the real minimum-drag band for a body of
    #: revolution at f ~ 6-7. So 8 sits above the physical band and above the
    #: 2026-08-05 champion's 6.20, and below the artefact — it clips the needle
    #: without touching the afterbody-lengthening the new base-drag term is
    #: supposed to produce (which is expected to land near f ~ 7.2).
    #:
    #: Shipped WITH that term deliberately: give the model a reason to lengthen
    #: the boat-tail and no fineness limit, and the exploit does not disappear,
    #: it just moves from the tail cone to the whole pod.
    #:
    #: pod-boom only — see `geometry_constraints`, where the integrated
    #: topology's own fineness is measured and this bound is shown not to apply.
    fineness_max = 8.0
    #: Boat-tail floor, as a multiple of d_eq. A PROXY for physics that used to
    #: be missing: before the afterbody term existed the buildup could not see
    #: closure angle at all, so the optimizer shortened the tail cone until a
    #: geometric floor stopped it. The rollout (docs/FUSELAGE_DRAG_PLAN.md 7) is
    #: measure-then-move — keep the floor one battery, then delete it as a
    #: measured no-op if the term has made it inactive.
    #:
    #: Named rather than written as a literal in `geometry_constraints` so the
    #: row the solver enforces and the slack the artifact reports cannot drift
    #: apart. It is reported by `diagnostics.afterbody.boat_tail_floor_active`,
    #: which is what the delete-or-keep decision is read from.
    boat_tail_min_d_eq = 1.8
    tip_dihedral_max_deg = 20.0  # raised to ~88 only by the continuous-cant study (solve.py)
    # Outer-panel cant ceiling for the two-panel dihedral form. 60 deg is a
    # MODEL limit, not a structural one: past it a Schrenk station on a
    # near-vertical panel stops meaning anything the critical-section stall
    # method can use (MODEL_DETAILS 3.4), so the wing would be optimized
    # against a stall model that cannot see it. Raise only with that model.
    outer_cant_max_deg = 60.0
    # Stations per region (fidelity, not design — geometry.station_grid). Kept
    # at 2+2 so the wing still presents four asb sections and the CasADi graph,
    # solve time and ~13 GB peak are unchanged from v3.
    WING_STATIONS_INNER = 2
    WING_STATIONS_OUTER = 2
    # Mass of one spar joiner block at a dihedral break, per side. v2 carried
    # this at every one of its three breaks and v3 deleted it with them; the
    # two-panel form has exactly one, and the study only prices honestly if the
    # kink pays for the joint it needs.
    DIHEDRAL_JOINER_KG = 0.016
    # usable fraction of the section's max thickness for a spar hole (skin +
    # liner clearance) — feeds the straight-spar fit constraint (section 9)
    SPAR_DEPTH_FRACTION = 0.70

    # --- discrete studies (MODEL_DETAILS 6.3): every entry is a candidate the
    # study PRICES via one full re-optimization — never an assumption. Only
    # genuinely discrete choices live here; everything else is continuous. ---
    fuselage_topology = "pod_boom"  # lofted pod + CF boom (spec layout)
    tail_type = "vtail"  # spec layout; conventional/T priced by the study
    # Puller adopted as the permanent default (user decision 2026-07-24,
    # after the M4.8 study: +10.7 min over the pusher — FINDINGS section 10).
    # The dv=None fixture keeps the spec pusher layout (validation continuity).
    motor_mount = "puller"
    # Declared order = greedy study order: the mount is the biggest CG lever,
    # so it is judged first (at the baseline) and topology/tail re-judge
    # under the adopted mount.
    discrete_options = {
        # PUSHER RETIRED as a candidate (user decision, 2026-07-31): pullers
        # only from here. It is not being assumed away — it was priced, twice,
        # and the second time was like-for-like. At the 245 mm chord cap the
        # pusher could not even reach the 0.08 static-margin floor, so the M4.12
        # comparison had to relax the floor to 0.05 to get a number at all
        # (106.55 vs the puller's 119.89 at 0.08). At 275 mm it converges
        # properly and still loses by 9.5 min at the SAME floor: 110.66 against
        # 120.12, both landing on SM exactly 0.0800 (FINDINGS section 15).
        # Re-pricing it every run cost ~5 min of solve for an answer that has
        # not changed in three sessions. The mount stays a declared attribute,
        # and the machinery for the study is untouched — putting "pusher" back
        # in this list is all it takes to re-open the question.
        "motor_mount": ["puller"],
        # Prop freed (user decision 2026-07-27): pitch is a real, cheap,
        # buy-it-and-bolt-it-on decision, so it is priced rather than declared.
        # Judged straight after the mount because the mount's installation
        # derate composes into the prop's (see PROP_CANDIDATES).
        #
        # WIDENED 2026-07-29 to measured folding props (see PROP_CANDIDATES). Was:
        # three were the whole prop library in 2026-07-27; 443 tables ship now.
        # Screened at the 2026-07-29 champion's operating point, the adopted
        # 11x7 ranks 119th of 441, and the leaders are all far coarser (an 11 in
        # 11x13 screens +25 min, so the lever is PITCH, not diameter — this is
        # the cruise-J-above-peak-eta-J diagnostic finally cashing out).
        # The prop need NOT fold (user, 2026-07-29), so the whole catalogue is
        # in scope rather than the one folding family these three came from.
        # Derived from PROP_CANDIDATES, never restated: two hand-maintained lists
        # of the same thing drift, and the one that drifts silently is the one
        # the study actually runs.
        "prop_choice": None,  # filled in below from PROP_CANDIDATES
        "fuselage_topology": ["pod_boom", "integrated"],
        "tail_type": ["vtail", "conventional", "ttail"],
        # Wing dihedral form (section 9). Discrete because the two are not
        # points of one family: "curve" is smooth and demands a straight spar
        # through it, "polyhedral2" has a kink and therefore a spar joint. That
        # is a build decision with a mass and a part count, so the study prices
        # it rather than assuming it — same posture as tail type and topology.
        "wing_dihedral_form": ["curve", "polyhedral2"],
    }

    #: Two-stage discrete studies (M5.3): `{attr: how many to re-solve in full}`.
    #: Declaring an attribute here ASSERTS that changing it moves nothing the
    #: airframe solve fixed — true of a propeller, false of a tail type — so the
    #: framework may rank its candidates at the champion's operating point with
    #: no NLP at all and hand the optimizer only the leaders
    #: (`solve.screen_discrete`).
    #:
    #: 4, not 1: the screen holds the airframe FIXED, so it cannot see a
    #: candidate that would repay its mass by reshaping the wing. Four full
    #: re-solves cost ~20 minutes and cover the screen being somewhat wrong;
    #: they also keep the incumbent priced, since it is re-solved as the
    #: baseline whatever the screen thinks of it.
    discrete_screen = {"prop_choice": 4}
    wing_dihedral_form = "curve"  # v3 incumbent; polyhedral2 re-priced every run

    # --- motor-mount installation effects (MODEL_DETAILS 2.4) — declared
    # uncalibrated ballparks the study prices, adjustable data not code.
    # Pusher: the prop works in the boom+tail wake (an optimism all runs
    # before 2026-07-24 silently omitted). Puller: clean inflow, but the
    # slipstream scrubs the pod (drag factor on the pod body) and the motor
    # mass rides the nose.
    MOUNT_EFFECTS = {
        "pusher": {"prop_eta_derate": 0.95, "pod_drag_factor": 1.00},
        "puller": {"prop_eta_derate": 1.00, "pod_drag_factor": 1.10},
    }

    # --- prop candidates (MODEL_DETAILS 2.1) — the study's declared shortlist.
    # All three are the same 11 in folding CAM-class blade at different PITCHES,
    # so the study isolates the one thing actually being chosen. Held
    # deliberately to one diameter (so the 190 g motor_prop point mass stays
    # honest and ground clearance does not silently change) and one 0.95 folding
    # knockdown, which composes with the mount's installation derate as before.
    #
    # Every table is now MEASURED APC data (2026-07-28). The 11x6 used to be a
    # synthetic pitch-blend of the 11x5.5E and 11x7E, because APC's thin-electric
    # line has no 11x6 — it jumps 5.5 to 7. Retiring the blend removed the one
    # candidate that was not data, and the real 11x6 turned out to carry 11% more
    # usable advance ratio than the blend predicted. The honest caveat is now a
    # different one: the real 11x6 is APC's THICKER SPORT section, not a thin
    # electric, so this shortlist is no longer a single blade family. Blade
    # section is a confound between the 11x6 and its two neighbours — read a
    # narrow 11x6 win with that in mind.
    # 2026-07-29: rebuilt on MEASURED Aero-Naut CAM folding data (UIUC PDB vol 3,
    # AIAA 2020-2762) instead of APC rigid tables times a 0.95 folding guess.
    # These ARE the props this aircraft was always trying to model, so
    # blade_derate is 1.00 — the folding penalty is in the measurement, and the
    # proxy derate on top would charge it twice. On the 2026-07-29 champion's
    # operating point that swap alone is worth +9.4 min at the SAME nominal prop
    # (measured CAM 11x7 127.7 vs rigid-proxy 11x7 118.3).
    #
    #: Largest propeller the AIRFRAME will take, inches. **Declared, not
    #: predicted** — the same posture as `placard_speed_ms`.
    #:
    #: The old blocker on widening was recorded as "prop ground clearance is
    #: unmodelled", and on inspection that framing does not survive contact with
    #: a FOLDING prop on a belly-landing airframe: the blades lie back along the
    #: fuselage when the motor stops, which is the entire point of a folder, so
    #: a stationary tip strike is not the binding case. What actually limits
    #: diameter here is handling and the nose structure — a builder's judgement,
    #: which is why it is declared rather than derived. 14 in on a 2 m span is
    #: already a large disc for a hand-launched model; raise it if you are
    #: willing to own the handling.
    #:
    #: Enforced in `powertrain()`, so a candidate added past it fails loudly
    #: rather than quietly shipping an airframe nobody agreed to.
    prop_diameter_max_in = 14.0

    # WIDENED TO THE WHOLE SHIPPED FOLDING CATALOGUE (2026-07-31, M5.3).
    # This list was hand-maintained at 8 entries because every candidate cost a
    # full ~5-minute NLP re-solve. It no longer does: `discrete_screen` below
    # shortlists them at the champion's operating point with no NLP at all
    # (solve.screen_discrete), so the candidate set can be everything the data
    # supports and the run still pays for four solves.
    #
    # The selection rule is the same one the hand-list followed, now stated once
    # instead of eight times: every MEASURED, FOLDING table that fits the
    # declared airframe diameter limit. Measured, because a fitted rigid table
    # times a folding guess charges the folding penalty twice (2026-07-29) —
    # which is also why `blade_derate` is 1.00 for all of them. Folding, because
    # a non-folding prop on a belly-landing airframe is a prop you break on
    # landing (the user's call, 2026-07-29, and the model cannot see it).
    #
    # Deriving it also removes a real hazard the old comment worried about: two
    # hand-maintained lists of the same thing drift, and the one that drifts
    # silently is the one the study runs.
    PROP_CANDIDATES = _folding_prop_candidates(prop_diameter_max_in)

    # Fill the study's candidate list from the data above, in the class body so
    # the two can never disagree. (discrete_options is already in the class
    # namespace here; PROP_CANDIDATES was not yet defined where it is declared.)
    discrete_options["prop_choice"] = list(PROP_CANDIDATES)


    # --- motor + propeller group mass (was one frozen 190 g point mass) ---
    # Split because the prop is now a DIAMETER choice, not a constant, and a
    # bigger disc that arrives weightless is a free lunch the optimizer would
    # happily eat. Anchored so the sum reproduces the frozen 190 g EXACTLY at
    # 11 in, which is what every champion up to M4.11 was solved against.
    MOTOR_MASS_KG = 0.145  # motor, mount and shaft adapter — prop-independent
    PROP_ASSY_MASS_KG_AT_REF = 0.045  # folding blades + folding spinner, at 11 in
    PROP_MASS_REF_DIAMETER_IN = 11.0
    #: Blade mass scales as D^2 if thickness were held constant and D^3 under
    #: pure geometric scaling; a folding hub scales more weakly than either.
    #: 2.4 is the middle of that range and matches how a carbon folding line's
    #: blade weights grow across 9-16 in. **Declared data, uncalibrated** — the
    #: honest way to improve it is to weigh two props, not to argue about it.
    PROP_MASS_DIAMETER_EXPONENT = 2.4
    #: Spec incumbent, re-priced by the study every run. The key changed with
    #: the derived candidate list (was "cam_11x6") — it is the SAME propeller:
    #: table `uiuc_ancf_11x6`, Aero-Naut CAM Folding 11x6, blade derate 1.00.
    prop_choice = "ancf_11x6"
    PROP_DIAMETER_M = 0.2794  # 11 in — common to every candidate
    # Fallback only. Every shipped candidate is MEASURED folding data and
    # declares blade_derate = 1.00, because the folding penalty is already in
    # the measurement and applying a proxy derate on top charges it twice. This
    # constant is what a candidate backed by a RIGID proxy table would pay, and
    # nothing in the derived list is.
    PROP_FOLDING_DERATE = 0.95

    # Straight trailing edge on the tail (user preference, 2026-07-29). Applies
    # to whichever tail type is built, since they share t_sweep. See the
    # constraint in constraints() for why it is close to free.
    straight_tail_te = True

    # --- tail policy + directional floor (MODEL_DETAILS section 8) ---
    TAIL_THROW_TE_M = 0.012  # available +/- TE throw at low rates (linkage geometry)
    TRIM_THROW_FRACTION = 1 / 3  # policy: cruise trim uses <= 1/3 of available throw
    # Without a floor fins optimize to zero and V-tails shed angle. Declared
    # value 0.030: the spec's own tail works out to Vv = 0.034, and ~0.02-0.04
    # is the class practice band.
    #
    # This used to say "LL has no yaw axis". Measured false on asb 4.2.10
    # (2026-08-06): LL answers sideslip, it just over-predicts Cn_beta by
    # 1.34-2.15x against a VLM ensemble. The floor stays a proxy for THAT
    # reason.
    #
    # Measuring it also VALIDATED the declared 0.030: it puts the champion's
    # Cn_beta at 0.0717/rad, inside the conventional 0.04-0.10/rad band. Do not
    # loosen it on the observation that the aeroplane still weathercocks at
    # gamma = 20 deg -- per degree that reads fine, per RADIAN it is 0.0121,
    # about 4x below the band. See MODEL_DETAILS 8.4 and FINDINGS 21;
    # aero.vlm_directional_check measures it on every champion.
    v_tail_volume_min = 0.030
    # stab-on-fin mount for the T-tail candidate: reinforced fin tip + joiner
    # hardware (declared ballpark, same uncalibrated caveat as the profiles)
    TTAIL_FIN_MOUNT_KG = 0.020
    POD_BAY_END_X = 0.410  # default bay aft end (spec); a variable since the saddle rework
    SADDLE_CHORD_FRAC = 0.60  # bay must carry the wing root to 60% chord (no floating wing)
    SADDLE_EMBED = 0.006  # pod top embeds this far above the wing chord plane
    POD_XS_SPEC = (0.068, 0.088)  # spec cross-section (w, h) at pod_xs = 1, pod_wh = 68/88
    #: Width:height limits for the pod section (`pod_wh`), a MODEL-validity bound
    #: rather than a style preference — the same idiom as `fineness_max`.
    #:
    #: Unlocked 2026-08-05. `pod_xs` used to scale BOTH dimensions from
    #: POD_XS_SPEC, so the pod could be made bigger but never wider or flatter,
    #: and the section shape was inherited from the spec sheet rather than
    #: chosen. It was locked deliberately (HANDOFF: "do not widen the fuselage
    #: parameterization until this is fixed") because the drag buildup read only
    #: `d_eq` — a ratio the objective was blind to would have been a flat
    #: manifold for IPOPT to wander on. That is no longer true: the loft's own
    #: wetted-area integral prices eccentricity (a superellipse of fixed area has
    #: least perimeter when square), and the afterbody term reads d_eq.
    #:
    #: The limits come from the model's own convention error. Closure angles use
    #: the d_eq-equivalent axisymmetric convention (MODEL_DETAILS 7.3), so the
    #: steeper principal plane is understated in tangent by sqrt(max(w/h, h/w)) —
    #: 14% at the spec's 68x88, and **24% at these bounds**. Past them the
    #: correlations being borrowed, and the Munk term's slender-body-of-revolution
    #: assumption, stop describing the section that was built.
    POD_WH_LIMITS = (0.65, 1.55)
    POD_WALL_CLEARANCE = 0.0035  # printed wall + foam liner per side
    #: CF tail boom outside diameter. One number, because it is three facts at
    #: once: the drawn tube, the drag body's diameter, and — since 2026-08-05 —
    #: the pod's END-CAP DIAMETER, since in pod-boom topology the cap IS the
    #: socket the boom plugs into. Those had drifted apart: the cap was a flat
    #: 12% of d_eq (7.4 mm at the champion) while the boom was 12 mm, i.e. the
    #: boom was LARGER than the hole it sockets into. `pod_dims` now derives
    #: `r_cap` from this, which is what `aircraft/speed_sample` already did.
    #:
    #: **A CONSTANT ON PURPOSE — do not promote it to a design variable without
    #: first giving the boom its physics (user decision, 2026-08-06).** Asked
    #: whether freeing it would move the answer, the honest reading of the model
    #: is that it would SHRINK to its lower bound, and that the shrink would be
    #: an artefact. Only one gradient acts on this number today — boom DRAG, via
    #: `boom_body(od=...)`, whose wetted area is linear in it — against one weak
    #: opposing term, the steeper afterbody closure that a smaller `r_cap`
    #: implies. What does NOT act on it:
    #:
    #:   - MASS. `structure_extras` charges the boom `0.056 * boom_len`, a flat
    #:     56 g/m annotated "12x10 CF". A 4 mm boom would weigh what a 12 mm one
    #:     weighs, so thinning it is free.
    #:   - STRUCTURE. `structure_constraints` calls `structures.spar_constraints`
    #:     exactly twice, both times for a WING spar. The boom has no stress and
    #:     no deflection check anywhere; the only constraint mentioning it is a
    #:     LENGTH one (`geometry_constraints`: an exposed boom must exist).
    #:
    #: So the optimizer would read a pure drag saving with no mass penalty and
    #: no stiffness floor, and buy a 5 mm tube holding a V-tail out on an arm
    #: that `tail_arm` may stretch to 1.2 m. That is the model failing to have
    #: been asked, not a design.
    #:
    #: This is the OPPOSITE case to `spar_od_center`'s ceiling, which was freed
    #: the same day: that bound was a stale duplicate of a fit constraint the
    #: model already enforced honestly, so removing it let real physics bind.
    #: This constant is the only thing standing in for physics that is absent.
    #:
    #: To reopen, in this order: (1) boom mass from `structures.tube_mass(od,
    #: wall, len)` with a `boom_wall` variable beside it, (2) a bending +
    #: deflection constraint under tail load over `tail_arm` — `spar_constraints`
    #: is already the right shape and should be reused, (3) accept that `r_cap`
    #: becomes symbolic, which `pod_dims` and the afterbody terms must tolerate.
    BOOM_OD_M = 0.012
    # packaging envelopes (m) — user-input data in the app (M5); spec values here
    COMPONENT_ENVELOPES = {
        "battery": {"length": 0.130, "width": 0.043, "height": 0.033},
        "esc": {"length": 0.055},
        "fc_gps": {"length": 0.060},
        # The motor can, as a cylinder that has to fit inside the nose (D3548
        # outrunner: the "35" is the stator, the CAN is ~42 mm). Declared,
        # adjustable data like every other envelope here — swap the motor and
        # this dict is the only thing that changes.
        #
        # It is here rather than on `MotorConfig` deliberately: the powertrain
        # model is an equivalent circuit and does not care how big the motor
        # is. This is a PACKAGING fact, and packaging is what this dict holds.
        "motor": {"diameter": 0.042, "length": 0.051},
    }

    # Architecture v4 (user decision 2026-07-26). Two independent changes that
    # pull in opposite directions, each for its own reason:
    #
    # PLANFORM goes smooth. The three independent chord ratios (v2/v3's r1-r3)
    # and the equal-width panels they sat on are retired: they were an arbitrary
    # discretization masquerading as design freedom, and the widths were never
    # optimizable at all. Chord is now one two-parameter superellipse family
    # (MODEL_DETAILS section 9.1) — with a rectangular wing and a straight taper
    # as EXACT members, not approximations — and the leading-edge convention is
    # a third variable spanning straight-LE through straight-quarter-chord to
    # straight-TE, so the optimizer chooses it rather than inheriting it.
    #
    # DIHEDRAL may go piecewise. The v3 curve delta(eta) = dihedral_tip*eta^d_exp
    # is retained as the incumbent, but a two-panel form (one break, free break
    # station, hard-cantable outer panel) is now a priced candidate beside it:
    # the curve family cannot express a flat inner wing with a steeply canted
    # tip, which at a binding projected-span cap is a blended winglet rather
    # than a dihedral distribution. See wing_dihedral_form below.
    DV_DEFAULTS = {
        # wing planform — superellipse chord curve (section 9.1)
        "span": 1.8, "c_root": 0.22,
        "taper": 150 / 220,  # tip/root ratio; 1.0 = rectangular
        "fullness": 1.0,  # 1 = straight taper, 2 = ellipse, >2 = fuller tip
        "le_shear": 0.0,  # 0 = straight LE, 0.25 = straight c/4, 1 = straight TE
        "dihedral_tip": 3.0, "d_exp": 0.5,  # dihedral CURVE form (section 9.2)
        # Wing joint station. 0.3889 = the spec's 700 mm carry-through over the
        # 1.8 m span — i.e. exactly what v3 expressed as center_width = 0.700.
        # Keeping the default here is what holds the spar mass (and so AUW, and
        # so every M1 number) continuous across the v3 -> v4 reparameterization;
        # a rounder-looking default silently moved it by 6 g.
        "eta_break": 0.700 / 1.8,
        # dihedral POLYHEDRAL2 form (section 9.3): the two panel angles
        "dihedral_inner": 3.0, "dihedral_outer": 3.0,
        "washout_tip": -2.0,
        # winglet (consumed only when self.winglet; lengths m, angles deg,
        # wl_cr is winglet-root chord as a fraction of the wing tip chord)
        "wl_len": 0.12, "wl_cant": 75.0, "wl_cr": 0.80, "wl_taper": 0.70, "wl_toe": -1.0,
        # fuselage loft (defaults reproduce the spec pod exactly — nose tip at
        # station 0, length 0.585; pod_bay_end variable since the saddle rework)
        # pod_wh is the WIDTH:HEIGHT ratio; the spec's 68 x 88 is the default, so
        # `pod_wh = 68/88` reproduces the frozen section exactly and every
        # pre-2026-08-05 number is the pod_wh = 0.7727 slice of the new family
        "pod_nose": 0.030, "pod_bay": 0.380, "pod_tail": 0.175, "pod_xs": 1.0,
        "pod_wh": 0.068 / 0.088,
        "pod_bay_end": 0.410,
        # tail (per-dimension, MODEL_DETAILS section 8; tail_scale retired).
        # Defaults reproduce the spec V-tail: 320 mm panels, chords 150 -> 110,
        # in-plane LE sweep atan(40/320) = 7.125 deg, 38 deg V-angle, hinge at
        # 73% chord (cs_frac 0.27). Fin vars consumed by conventional/T only.
        "tail_arm": 0.700,
        "t_span": 0.640, "t_c_root": 0.150, "t_taper": 110 / 150,
        "t_sweep": 7.125, "t_dihedral": 38.0, "cs_frac": 0.27,
        "fin_height": 0.180, "fin_c_root": 0.120, "fin_taper": 0.70,
        "fin_sweep": 15.0,
        # balance + structure
        "spar_od_center": 0.010, "spar_wall_center": 0.001,
        "spar_od_outer": 0.008, "spar_wall_outer": 0.001,
        "ballast_kg": 0.070, "x_battery": 0.115,
    }
    min_effective_dihedral_deg = 2.0  # lateral-stability proxy for an aileron ship

    @property
    def pitch_control_name(self) -> str:
        """Framework hook (aero trim / solve): the pitch-trim surface's name."""
        return "ruddervator" if self.tail_type == "vtail" else "elevator"

    def trim_deflection_limit_deg(self, dv: dict | None = None):
        """Framework hook (solve): the throw POLICY made geometric — trim may
        use <= 1/3 of the declared TE throw, so the degree cap follows from the
        control chord (cs_frac x tail mean chord). A bigger control fraction
        buys effectiveness per degree but pays in allowed degrees — a real
        trade, not a free knob. Symbolic-safe."""
        d = self.DV_DEFAULTS | (dv or {})
        c_cs = d["cs_frac"] * d["t_c_root"] * (1 + d["t_taper"]) / 2
        return (180 / np.pi) * self.TRIM_THROW_FRACTION * self.TAIL_THROW_TE_M / c_cs

    def _wing(self, d: dict) -> dict:
        """The whole semi-span wing as one dict, shared by geometry, constraints
        and the mass model so they cannot drift apart (the v3 rule, widened).

        Keys: `etas` (arc-fraction stations, root 0 -> tip 1), `chords`, `le_x`
        (streamwise LE offset), `widths` and `dihedrals` per panel, plus the
        running `ys`/`zs` placement, `areas`, and the arc/projected centroid of
        each panel. Symbolic-safe throughout: the only branching is on
        self.wing_dihedral_form, a plain string.

        Panels are placed by ARC length — `span` is material span and the
        front-view width falls out of each panel's cos(dihedral) — which is what
        makes the projected-span cap exact at high cant (section 9.3).
        """
        semi = d["span"] / 2
        curve = self.wing_dihedral_form == "curve"
        # The joint station exists in both forms (spar break, panel break); only
        # the two-panel form additionally changes dihedral across it.
        eta_break = d["eta_break"]
        etas = geometry.station_grid(
            eta_break, self.WING_STATIONS_INNER, self.WING_STATIONS_OUTER
        )
        chords = geometry.superellipse_chords(etas, d["c_root"], d["taper"], d["fullness"])
        le_x = geometry.le_offsets(chords, d["le_shear"])

        widths = [(etas[k + 1] - etas[k]) * semi for k in range(len(etas) - 1)]
        if curve:
            # sample delta(eta) = dihedral_tip * eta^d_exp at each panel midpoint
            # (midpoint rule for the arc integral). eta_mid > 0 always.
            dihedrals = [
                d["dihedral_tip"] * ((etas[k] + etas[k + 1]) / 2) ** d["d_exp"]
                for k in range(len(widths))
            ]
        else:
            # piecewise constant, exactly two values. The grid puts a station ON
            # the break, so which panels are inboard is an INDEX question — no
            # comparison against a design-variable value anywhere.
            n_in = self.WING_STATIONS_INNER
            dihedrals = [d["dihedral_inner"]] * n_in + [d["dihedral_outer"]] * (
                len(widths) - n_in
            )

        ys, zs = [0.0], [0.0]
        for w, ang in zip(widths, dihedrals):
            ys.append(ys[-1] + w * np.cosd(ang))
            zs.append(zs[-1] + w * np.sind(ang))
        areas = geometry.panel_areas(widths, chords)
        # Roll-moment arm for the lateral floor is the PROJECTED y of the panel
        # centroid, not its arc distance: a canted panel's restoring moment acts
        # on its front-view arm. v3 used arc distance, which barely differed at
        # 4 deg but would hand a 60 deg outer panel a 2x arm it does not have.
        y_centroids = [(ys[k] + ys[k + 1]) / 2 for k in range(len(widths))]
        return {
            "etas": etas, "chords": chords, "le_x": le_x, "widths": widths,
            "dihedrals": dihedrals, "ys": ys, "zs": zs, "areas": areas,
            "y_centroids": y_centroids, "semi": semi, "eta_break": eta_break,
        }

    def _wing_curve_z(self, d: dict, eta):
        """Analytic curve height z(eta) via the small-angle integral
        semi * delta_tip[rad] * eta^(d_exp+1) / (d_exp+1) — feeds the
        straight-spar sag constraint (documented approximation, section 9;
        sin(delta) ~ delta is <= 11% high at the 20 deg tip-angle cap)."""
        q1 = d["d_exp"] + 1
        return (d["span"] / 2) * (np.pi / 180) * d["dihedral_tip"] * eta**q1 / q1

    @staticmethod
    def _trapezoid(c_root, taper, panel_len):
        """(MAC, arc distance root -> MAC station) of one linearly tapered
        panel — places a surface's AC including sweep. Symbolic-safe."""
        mac = (2 / 3) * c_root * (1 + taper + taper**2) / (1 + taper)
        s_mac = panel_len * (1 + 2 * taper) / (3 * (1 + taper))
        return mac, s_mac

    def design_variables(self, opti, inits: dict | None = None) -> dict:
        """Full-vehicle variables (M3+). Architecture mapping: span and taper act
        on the outer wing panels; the tail is per-dimension (span, root chord,
        taper, sweep, V-/fin angle, hinge fraction — MODEL_DETAILS section 8) and
        slides on the boom via tail_arm; spars are continuously sized
        (MODEL_DETAILS 1.3); balance via ballast mass and battery station.
        Cruise-state vars live in solve, not here."""
        i = self.DV_DEFAULTS | (inits or {})
        bounds = {
            "span": (1.5, self.span_cap_m), "c_root": (0.16, self.c_root_max_m),
            # superellipse chord curve (section 9.1). taper = 1.0 is a
            # rectangular wing and fullness = 1.0 a straight taper, so both stay
            # exactly reachable rather than merely approachable; the upper
            # fullness bound of 4 is well past an ellipse (2) and into
            # held-chord planforms.
            "taper": (0.35, 1.0), "fullness": (1.0, 4.0),
            # LE convention as a continuous variable: 0 straight LE, 0.25
            # straight quarter-chord, 1 straight TE (section 9.1).
            "le_shear": (0.0, 1.0),
            # Where the wing is JOINTED: end of the carry-through spar, start of
            # the outer spar, and the one station a panel break may sit at. It
            # exists in both dihedral forms — a built wing is jointed somewhere
            # regardless — and inherits the freedom v3 carried as center_width.
            # The forms differ in exactly one thing: whether the dihedral is
            # allowed to CHANGE here (section 9.3).
            "eta_break": (0.25, 0.85),
            "washout_tip": (-4.0, 0.0),
            # tail_arm drives overall aircraft length + boom length — genuinely
            # wide bounds so total length is an optimization outcome
            "tail_arm": (0.40, 1.20),
            # per-dimension tail (section 8): span/chord/taper/sweep free within
            # a type; hinge fraction free per the user's 0.2-0.4 decision
            "t_span": (0.25, 1.20), "t_c_root": (0.06, 0.22),
            "t_taper": (0.40, 1.0), "t_sweep": (0.0, 25.0),
            "cs_frac": (0.20, 0.40),
            # Spar tubes. The OD ceilings are deliberately SLACK — they are
            # numerical backstops, not the physics. What actually limits a spar
            # is that it must fit inside the section it runs through, and that
            # is enforced symbolically in geometry_constraints against the
            # chord the optimizer is choosing (`spar_od <= depth(c)`, plus the
            # curve's sag).
            #
            # 14 mm used to be the ceiling here, and FINDINGS §2 records its
            # origin as "fit in the root section" — i.e. the SAME constraint,
            # hard-coded. It equals 0.70*t_c*c_root evaluated at c_root = 0.22 m
            # (14.17 mm) and was frozen when c_root was not yet free. It is now:
            # at the 0.275 m c_root cap the section admits 17.71 mm, so the box
            # was silently overriding the real constraint by up to 3.7 mm and
            # holding `spar_od_center` active in every recent champion (§19.4).
            # A duplicated constraint that binds before the honest one is worse
            # than no constraint — it answers a question the model can already
            # answer, at a value that stopped being true.
            #
            # 20 mm clears the widest section any declared c_root can offer, so
            # the fit constraint is what binds. Keep a finite ceiling regardless:
            # the box is what `detect_simple_bounds` lifts out of `g`, and an
            # unbounded OD lets an interior-point iterate wander somewhere the
            # tube algebra is meaningless.
            # The OUTER spar's 12 mm ceiling was the same artefact as the
            # centre's 14 mm and was active alongside it, so freeing one alone
            # would only have moved the binding row. It is freed to the same
            # 20 mm, because everything that should limit it already does:
            # `spar_od_outer <= spar_od_center` (structure_constraints, so the
            # outer tube can still socket into the centre joiner), the section
            # fit at its own outboard stations, and stress + tip deflection at
            # 5 g through `structures.spar_constraints`.
            #
            # The LOWER bounds are guards, not physics — nothing wants a thin
            # spar, and stress alone would keep them off zero. They exist
            # because `structures.tube` forms `id = od - 2*wall` and an
            # interior-point iterate may pass through points its constraints
            # forbid: below od = 2*wall the section area and I change SIGN, and
            # the solve is then optimizing a tube turned inside out rather than
            # rejecting the point. `wall <= od/2 * 0.45` says the same thing as
            # a constraint; this says it as a box, which IPOPT cannot violate.
            # Same reasoning as geometry.smooth_floor.
            "spar_od_center": (0.006, 0.020), "spar_wall_center": (0.0006, 0.002),
            "spar_od_outer": (0.005, 0.020), "spar_wall_outer": (0.0005, 0.0018),
            # x_battery's real bounds are symbolic (inside the lofted bay,
            # geometry_constraints) — the box bound is just a wide backstop
            "ballast_kg": (0.0, 0.200), "x_battery": (-0.10, 0.40),
            "pod_nose": (0.030, 0.25), "pod_bay": (0.20, 0.55),
            "pod_xs": (0.75, 1.30), "pod_bay_end": (0.40, 0.62),
            "pod_wh": self.POD_WH_LIMITS,
        }
        # Dihedral form decides which angles exist at all — the same pattern as
        # tail_type below. Declaring the unused ones anyway would leave the NLP
        # with variables no constraint touches.
        if self.wing_dihedral_form == "curve":
            # tip-angle cap matches the old per-panel cap; the exponent spans
            # simple dihedral (0) to a strongly tip-loaded curve
            bounds |= {
                "dihedral_tip": (0.0, self.tip_dihedral_max_deg), "d_exp": (0.0, 2.0),
            }
        else:
            # Two panels, breaking at the joint the wing already has. The inner
            # panel keeps the ordinary dihedral cap; only the outer one may cant
            # hard, which is the whole point of the form.
            bounds |= {
                "dihedral_inner": (0.0, self.tip_dihedral_max_deg),
                "dihedral_outer": (0.0, self.outer_cant_max_deg),
            }
        if self.fuselage_topology == "pod_boom":
            # integrated topology derives its cone length from tail_arm instead
            bounds["pod_tail"] = (0.10, 0.45)
        if self.tail_type == "vtail":
            # V-angle free: trades vertical vs horizontal tail effectiveness
            # against the declared Vv floor
            bounds["t_dihedral"] = (20.0, 55.0)
        else:
            # conventional / T-tail: the fin gets its own dimensions
            bounds |= {
                "fin_height": (0.08, 0.40), "fin_c_root": (0.05, 0.20),
                "fin_taper": (0.40, 1.0), "fin_sweep": (0.0, 35.0),
            }
        if self.winglet:
            # cant floor 55 deg keeps the panel a genuine winglet — below that it
            # is a span extension the Schrenk stall model cannot see (it is
            # excluded from the main wing's stations)
            bounds |= {
                "wl_len": (0.05, 0.30), "wl_cant": (55.0, 88.0),
                "wl_cr": (0.40, 0.95), "wl_taper": (0.50, 1.0), "wl_toe": (-3.0, 3.0),
            }
        return {
            k: opti.variable(init_guess=i[k], lower_bound=lo, upper_bound=hi)
            for k, (lo, hi) in bounds.items()
        }

    def pod_dims(self, d: dict) -> dict:
        """Loft stations from a (default-filled) design dict. Symbolic-safe.

        Anchor: the bay's aft end is fixed at POD_BAY_END_X (wing-saddle joint);
        the nose grows forward from it, the tail cone aft. Integrated topology
        runs the cone to the tail block (station from tail_arm) instead of
        using the pod_tail variable.

        `d_eq` and `r_cap` are derived here rather than by each caller: d_eq was
        being recomputed in three places, and r_cap is now a design EXPRESSION
        (the end cap is the 12 mm boom socket, so as a fraction it shrinks as
        the pod grows) that the loft, the drag buildup and the brief must all
        agree on."""
        # Section: `pod_xs` sizes it, `pod_wh` shapes it, and the two are
        # ORTHOGONAL by construction — w*h = (spec product) * pod_xs^2 whatever
        # the ratio, so `d_eq` depends on pod_xs alone. That matters because
        # every proportion floor, the fineness ceiling and the whole afterbody
        # term are written against d_eq: a ratio that moved it would silently
        # re-scale six constraints while pretending to change only shape.
        d_eq = (self.POD_XS_SPEC[0] * self.POD_XS_SPEC[1]) ** 0.5 * d["pod_xs"]
        ratio = d["pod_wh"] ** 0.5
        w = d_eq * ratio
        h = d_eq / ratio
        # The NARROW dimension, whichever it now is. `min` would be a branch on
        # a design-variable value (forbidden once dv is symbolic), so this is the
        # smooth min — `-max(-w, -h)` through the same hinge every other guard
        # here uses. tau is 0.1 mm: at w == h it under-reports by tau/2, i.e. it
        # errs toward the stricter constraint, which is the safe direction for a
        # dimension that has to admit a motor and a boom.
        d_min = -geometry.smooth_floor(-w, floor=-h, tau=1e-4)
        bay_end = d["pod_bay_end"]
        bay_start = bay_end - d["pod_bay"]
        nose_tip = bay_start - d["pod_nose"]
        if self.fuselage_topology == "integrated":
            tail_len = (WING_X_LE + 0.25 * 0.201 + d["tail_arm"]) - bay_end
            # tail-block joint, not a socket: the printed cone runs into the
            # tail block itself, so the cap keeps the existing 12% convention
            r_cap = 0.12
        else:
            tail_len = d["pod_tail"]
            # Against the NARROW dimension, not d_eq. A round tube goes through
            # the narrow one: at d_eq the cap face works out 10.5 x 13.7 mm and
            # a 12 mm boom still does not fit through it, which is the very
            # inconsistency this derivation exists to close.
            r_cap = self.BOOM_OD_M / d_min
        return {
            "w": w, "h": h, "d_eq": d_eq, "d_min": d_min, "r_cap": r_cap,
            "nose_tip": nose_tip, "bay_start": bay_start,
            "bay_end": bay_end, "tail_len": tail_len,
            "length": d["pod_nose"] + d["pod_bay"] + tail_len,
        }

    def nose_split(self, d: dict) -> dict:
        """Where the printed pod ends and the NOSECONE begins. Symbolic-safe.

        The loft is one continuous body running to a 0.1 mm point, because it is
        the **outer mould line** — the shape the air sees, which is the pod and
        the nosecone together. Nobody builds that. What gets built is a pod
        whose front is a roughly flat bulkhead with a circular hole for the
        motor, plus a separate nosecone that covers the motor and fairs the
        front out to the spinner. Until this, no artifact said so: the builder
        got a pointed body with no cut station and no opening diameter.

        The split is DERIVED, not chosen, and it is the same arithmetic as the
        motor-fit constraint read backwards. The nose section grows aft, so
        there is exactly one station where the interior first clears the can:

            t_face = 1 - sqrt(1 - r_req^2),   r_req = (motor_od + 2*wall) / width
            x_face = nose_tip + pod_nose * t_face

        Forward of it the body is too narrow to hold the motor — so that is the
        bulkhead, everything ahead of it is nosecone, and the constraint's whole
        job is to keep `pod_nose - x_face` at least a can long.

        This is the FORWARD-most valid bulkhead. Where the constraint has slack
        the motor could sit further aft; forward-most is reported because it is
        what a puller is built to, and because it is the position the constraint
        is written against — a report that picked a different one would be
        describing an aeroplane the NLP never priced.

        No mass appears or disappears here: the pod mass model integrates the
        whole loft's wetted area, so the nosecone is already paid for as part of
        it. What moves is the MOTOR's station — see `structure_extras`.
        """
        p = self.pod_dims(d)
        motor = self.COMPONENT_ENVELOPES["motor"]
        can_w = motor["diameter"] + 2 * self.POD_WALL_CLEARANCE
        # against the NARROW dimension — a round can passes through the smaller
        # of width and height, and since `pod_wh` was unlocked that is no longer
        # always the width
        r_req = can_w / p["d_min"]
        # the same guard the constraint carries: an iterate whose section is
        # narrower than the can must not produce sqrt(negative)
        behind = np.sqrt(geometry.smooth_floor(1 - r_req**2))
        cone_len = d["pod_nose"] * (1 - behind)
        return {
            "r_face": r_req,
            "cone_len": cone_len,                        # nosecone (fairing) length
            "x_face": p["nose_tip"] + cone_len,          # bulkhead station
            "face_w": p["w"] * r_req,                    # bulkhead outer section
            "face_h": p["h"] * r_req,
            "opening": motor["diameter"],                # the hole in it
            "usable_nose": d["pod_nose"] * behind,       # bulkhead -> bay start
            "x_motor": p["nose_tip"] + cone_len + motor["length"] / 2,
        }

    def prop_assembly_mass_kg(self, diameter_in: float | None = None) -> float:
        """Folding blades + spinner for one candidate, kg.

        Diameter is a design CHOICE now, so its mass has to be one too — a 14 in
        disc is roughly 1.7x the 11 in prop's mass, all of it on the longest
        lever the airframe has (the nose, for a puller). Letting it arrive
        weightless would hand the optimizer free thrust and quietly move the CG.
        """
        if diameter_in is None:
            diameter_in = self.PROP_CANDIDATES[self.prop_choice]["diameter_in"]
        ratio = float(diameter_in) / self.PROP_MASS_REF_DIAMETER_IN
        return self.PROP_ASSY_MASS_KG_AT_REF * ratio**self.PROP_MASS_DIAMETER_EXPONENT

    def _pod_loft(self, d: dict):
        """The pod body itself. Symbolic-safe — this one is on the NLP path,
        because `parasite_bodies` reads its wetted area and volume."""
        from planeopt import fuselage

        p = self.pod_dims(d)
        # pod top always meets the wing root plane (z = 0) with a small embed —
        # derived from pod height, so a shrunken pod can never leave the wing
        # floating above the fuselage
        z_c = self.SADDLE_EMBED - p["h"] / 2
        return fuselage.loft(
            d["pod_nose"], d["pod_bay"], p["tail_len"], p["w"], p["h"],
            x_nose=p["nose_tip"], z_c=z_c, r_cap=p["r_cap"],
        )

    def fuselage_lofts(self, dv: dict | None = None) -> list:
        """Framework hook (solve.run viz twin): every body worth DRAWING.

        The pod plus, in pod-boom topology, the boom — which until now had no
        loft at all, so the three-view and the interactive model showed a pod
        and a tail with empty space between them.

        Drag and mass do not come from here (the boom's are `boom_body` and the
        aircraft's structure model), so adding a body to this list cannot
        double-count anything. `parasite_bodies` takes the pod from `_pod_loft`
        directly rather than indexing this list, so the two cannot drift.
        """
        from planeopt import fuselage

        d = self.DV_DEFAULTS | (dv or {})
        p = self.pod_dims(d)
        lofts = [self._pod_loft(d)]
        if self.fuselage_topology == "pod_boom":
            pod_end = p["bay_end"] + p["tail_len"]
            x_tail = WING_X_LE + 0.25 * 0.201 + d["tail_arm"]
            lofts.append(
                fuselage.boom_loft(
                    pod_end, x_tail - pod_end,
                    od=self.BOOM_OD_M,
                    z_c=self.SADDLE_EMBED - p["h"] / 2,
                )
            )
        return lofts

    def geometry_constraints(self, opti, dv, V, deflection_deg=None) -> None:
        """Aircraft-specific manufacturing/geometry/throw constraints (symbolic-safe)."""
        w = self._wing(dv)
        c_tip = w["chords"][-1]
        # tip Reynolds floor (project rule; MODEL_DETAILS section 4).
        # Divided through by the floor so the row reads as a ratio against 1
        # rather than as a residual of order 1e5. Same feasible set; the
        # difference is what the SOLVER sees, and a constraint vector that
        # spans ten decades is what made the hard corners take hundreds of
        # iterations (FINDINGS §14.5). Keep new constraints dimensionless.
        opti.subject_to(1.225 * V * c_tip / 1.81e-5 / 90e3 >= 1.0)
        # Print bed: chord is already bounded by `c_root_max_m` (see the class
        # attribute for the 45-degree bed-diagonal arithmetic behind the number).
        # (v3's "outer panels must exist" constraint is gone with center_width —
        # the break station's own bounds guarantee both regions are non-empty.)
        # manufacturing span cap on PROJECTED span: the dv "span" is material
        # (arc) span; front-view width comes from each panel's cos(dihedral),
        # plus the winglet's y-projection when present
        proj_semi = w["ys"][-1]
        proj_span = 2 * proj_semi
        if self.winglet:
            proj_span = proj_span + 2 * dv["wl_len"] * np.cosd(dv["wl_cant"])
            # winglet mean-chord Reynolds floor: relaxed vs the 90k tip rule
            # (small vertical surface, tolerates more drag creep than the wing)
            c_wl_mean = c_tip * dv["wl_cr"] * (1 + dv["wl_taper"]) / 2
            opti.subject_to(1.225 * V * c_wl_mean / 1.81e-5 / 60e3 >= 1.0)
            # winglet stays shorter than the last wing panel (buildable socket)
            opti.subject_to(dv["wl_len"] <= w["widths"][-1])
        opti.subject_to(proj_span <= self.span_cap_m)
        # lateral-stability proxy: roll-moment-weighted dihedral floor. Dihedral's
        # restoring moment scales with panel area x spanwise arm, so the weight is
        # A_i * y_centroid_i — without the arm the optimizer games the metric by
        # piling dihedral inboard where it buys no roll stiffness. (The optimizer
        # cannot see dihedral's benefit at all — LL has no lateral DOF — so this
        # floor is the only thing keeping the wing from going flat.)
        panels = list(zip(w["areas"], w["y_centroids"], w["dihedrals"]))
        w_sum = sum(a * y for a, y, _ in panels)
        # credit per panel is sin*cos, not the raw angle: the restoring moment
        # needs both a sideflow AoA (sin) and a vertical force component (cos),
        # so credit ~ d at small angles and -> 0 as a panel goes vertical — a
        # near-vertical panel (continuous-cant study) cannot game the floor.
        # The winglet is excluded entirely (conservative).
        credit = lambda d: (180 / np.pi) * np.sind(d) * np.cosd(d)
        eff_dihedral = sum(a * y * credit(d) for a, y, d in panels) / w_sum
        opti.subject_to(eff_dihedral >= self.min_effective_dihedral_deg)

        # --- spar fit: the tube must fit inside the section it runs through ---
        # Build standard (unchanged): both tube spars are STRAIGHT, so spar
        # holes are drillable in a straight line. What differs between the two
        # dihedral forms is whether the wing bends AROUND that straight spar.
        # A design that cannot pass a sufficiently sized spar is unbuildable, so
        # this is a hard geometry constraint, not a priced penalty.
        eta_b = w["eta_break"]
        tc = asb.Airfoil(self.wing_airfoil).max_thickness()  # numeric (discrete outer loop)
        depth = lambda c: self.SPAR_DEPTH_FRACTION * tc * c
        # chord at a station, from the same curve the geometry uses
        c_at = lambda e: geometry.superellipse_chords(
            [0.0, e, 1.0], dv["c_root"], dv["taper"], dv["fullness"]
        )[1]
        c_root_dv = w["chords"][0]

        if self.wing_dihedral_form == "curve":
            # The curve sags away from every straight line drawn through it, so
            # each spar run has to carry that sag plus its own diameter. At
            # d_exp = 0 the sag is identically zero: simple dihedral always fits.
            def sag(eta_a, eta_bb, eta_x):
                # vertical deviation of the (convex) analytic curve below the
                # straight chord between the spar's ends, at station eta_x.
                # eta arguments must stay > 0: CasADi's symbolic-exponent power
                # is exp(q ln eta), whose q-derivative is NaN at eta = 0.
                za, zb = self._wing_curve_z(dv, eta_a), self._wing_curve_z(dv, eta_bb)
                chord_z = za + (zb - za) * (eta_x - eta_a) / (eta_bb - eta_a)
                return chord_z - self._wing_curve_z(dv, eta_x)

            sag_center = self._wing_curve_z(dv, eta_b) / 2 - self._wing_curve_z(dv, eta_b / 2)
            opti.subject_to(sag_center + dv["spar_od_center"] <= depth(c_root_dv))
            eta_o = eta_b + 0.85 * (1 - eta_b)  # outer spar end (structures run)
            for frac in (0.35, 0.7):  # sag deepest inboard, chord thinnest outboard
                eta_x = eta_b + frac * (eta_o - eta_b)
                opti.subject_to(sag(eta_b, eta_o, eta_x) + dv["spar_od_outer"] <= depth(c_at(eta_x)))
        else:
            # Two straight panels: each spar runs inside a PLANAR panel, so the
            # sag against its own run is identically zero and the kink is carried
            # by a joiner block instead (DIHEDRAL_JOINER_KG, charged in
            # structure_extras). What remains is the ordinary fit check — the
            # tube must clear the section depth at the thinnest station of its
            # run, which is that run's outboard end.
            opti.subject_to(dv["spar_od_center"] <= depth(c_at(eta_b)))
            eta_o = eta_b + 0.85 * (1 - eta_b)
            opti.subject_to(dv["spar_od_outer"] <= depth(c_at(eta_o)))

        # --- tail (MODEL_DETAILS section 8) ---
        t_c_mean = dv["t_c_root"] * (1 + dv["t_taper"]) / 2
        if self.straight_tail_te:
            # Build convention (user decision 2026-07-29), pinned as a SHAPE not
            # a number so it survives whatever taper and span the optimizer picks:
            # sweep the leading edge back by exactly the chord the taper removes,
            # and the trailing edge comes out vertical.
            #
            # Free: sweep is defined at the LE, so with t_sweep = 0 the taper
            # rakes the TE forward — and the optimizer parks there because sweep
            # is a flat direction (the AC placement in _tail_wings cancels the
            # moment arm it would otherwise buy). Costs a degree of freedom that
            # was not buying anything, and the root moves slightly forward, which
            # shortens the boom a little.
            #
            # Worth more than looks: the hinge is a constant CHORD FRACTION, so a
            # vertical TE also makes the hinge line square to the root — the
            # control surface becomes a plain trapezoid to cut, seal and set.
            semi_t = dv["t_span"] / 2
            opti.subject_to(
                semi_t * np.tand(dv["t_sweep"]) == dv["t_c_root"] * (1 - dv["t_taper"])
            )
        # tail mean-chord Reynolds floor: relaxed vs the 90k wing-tip rule
        # (small surface — same precedent as the winglet's 60k)
        opti.subject_to(1.225 * V * t_c_mean / 1.81e-5 / 60e3 >= 1.0)
        if deflection_deg is not None:
            # throw policy made geometric: the degree cap follows from the free
            # hinge fraction (see trim_deflection_limit_deg)
            limit = self.trim_deflection_limit_deg(dv)
            opti.subject_to(deflection_deg <= limit)
            opti.subject_to(deflection_deg >= -limit)
        # directional proxy (MODEL_DETAILS 3.4): a declared vertical-tail-volume
        # floor — without it fins optimize to zero and V-tails shed angle. l_v ~
        # tail_arm (CG sits near the wing AC at this fidelity); reference S*b is
        # the wing's. NOT because "LL has no yaw axis" (measured false, 8.4) but
        # because LL's yaw axis is the right shape at the wrong magnitude.
        s_wing = 2 * sum(a for a, _, _ in panels)
        if self.tail_type == "vtail":
            # effective vertical area of a V-tail: S_tail * sin^2(dihedral)
            s_v_eff = dv["t_span"] * t_c_mean * np.sind(dv["t_dihedral"]) ** 2
        else:
            fin_c_mean = dv["fin_c_root"] * (1 + dv["fin_taper"]) / 2
            opti.subject_to(1.225 * V * fin_c_mean / 1.81e-5 / 60e3 >= 1.0)
            s_v_eff = dv["fin_height"] * fin_c_mean
        vv = s_v_eff * dv["tail_arm"] / (s_wing * 2 * proj_semi)
        opti.subject_to(vv >= self.v_tail_volume_min)

        # fuselage packaging (MODEL_DETAILS 7.2) — envelopes are declared data
        # (user input in the app), spec values for the sample
        p = self.pod_dims(dv)
        self.packaging_constraints(opti, dv, p)
        # wing saddle carry-through (MODEL_DETAILS 7.2): the constant-section
        # bay must physically carry the wing root — start ahead of the LE and
        # run to SADDLE_CHORD_FRAC of root chord. Without this the optimizer
        # shrinks the pod and leaves the wing floating (unbuildable).
        opti.subject_to(p["bay_start"] <= WING_X_LE - 0.010)
        opti.subject_to(p["bay_end"] >= WING_X_LE + self.SADDLE_CHORD_FRAC * dv["c_root"])
        # proportion floors (streamlined family, MODEL_DETAILS 7.2): nose >= 1.0
        # d_eq, boat-tail >= 1.8 d_eq — every candidate stays fuselage-shaped
        # (the spec pod's 30 mm nose predates these; dv=None fixture is exempt)
        d_eq = p["d_eq"]
        opti.subject_to(dv["pod_nose"] >= 1.0 * d_eq)
        # THE MOTOR HAS TO FIT INSIDE THE NOSE. Nothing checked this until
        # 2026-08-05, and the optimizer had been shrinking the pod section for
        # runs: the 2026-08-05 champion's nose offers 25.8 mm of can-width room
        # for a 51 mm can, i.e. it is short by a factor of two. A design that
        # cannot physically hold its own motor is not a cheaper aeroplane, it is
        # not an aeroplane.
        #
        # This asserts NOTHING about how the motor is mounted — no firewall
        # station, no plate, no bolt pattern. The loft is the outer mould line
        # (pod plus the nosecone that completes it), and the only claim made
        # here is that a cylinder of the can's size fits inside that outline,
        # ahead of the bay, however it is actually held.
        #
        # The nose arc `r(t) = sqrt(1 - (1-t)^2)` inverts in closed form, so
        # this needs no station search. The interior first clears the can at
        # `t = 1 - sqrt(1 - r_req^2)`, leaving `pod_nose * sqrt(1 - r_req^2)` of
        # usable nose behind it. The binding dimension is the NARROW one
        # (`d_min`, a smooth min since `pod_wh` was unlocked), and a superellipse
        # of shape >= 2 inscribes a circle of its own half-breadth, so the
        # narrow-dimension test is the circle test.
        #
        # Ahead of the BAY on purpose: the bay's contents are packed by the
        # rows below (battery, ESC, FC+GPS), and a motor allowed to borrow bay
        # length would be counted in neither place.
        if self.motor_mount == "puller":
            motor = self.COMPONENT_ENVELOPES["motor"]
            can_w = motor["diameter"] + 2 * self.POD_WALL_CLEARANCE
            # section can enclose the can at all (also what keeps r_req <= 1)
            opti.subject_to(p["d_min"] / can_w >= 1.0)
            # `nose_split` owns the arithmetic, so the row the solver enforces
            # and the bulkhead station the builder is handed cannot drift apart
            usable_nose = self.nose_split(dv)["usable_nose"]
            opti.subject_to(usable_nose / motor["length"] >= 1.0)
        if self.fuselage_topology == "pod_boom":
            opti.subject_to(dv["pod_tail"] >= self.boat_tail_min_d_eq * d_eq)
            # Fineness ceiling (`fineness_max`) — a MODEL-validity bound, kept
            # dimensionless per the standing rule. Landing on it is a defect
            # report, not an optimum.
            #
            # pod-boom ONLY, and that is a measurement rather than an oversight:
            # the integrated topology's body runs from the nose to the tail
            # block, so its length is set by `tail_arm` and it sits at f = 14.7
            # at the declared defaults. Imposing f <= 8 there does not BOUND
            # that candidate, it deletes it — the only way to satisfy it is a
            # maximally fat pod on a minimum tail arm, so a priced alternative
            # in the topology study would quietly become a garbage design that
            # still converged. The needle exploit therefore remains open for
            # integrated; the champion diagnostics report fineness for both
            # topologies so a run that finds it says so (HANDOFF).
            opti.subject_to(p["length"] / (self.fineness_max * d_eq) <= 1.0)
            # an exposed boom must exist: pod tail cap clears the tail block
            x_tail = WING_X_LE + 0.25 * 0.201 + dv["tail_arm"]
            opti.subject_to(p["bay_end"] + p["tail_len"] + 0.10 <= x_tail)

    def packaging_constraints(self, opti, dv, p) -> None:
        """What has to fit inside the bay (MODEL_DETAILS 7.2). Symbolic-safe.

        Its own method so a variant can replace the equipment model without
        re-stating the wing saddle, the proportion floors, the motor-fit row or
        anything else `geometry_constraints` owns. `aircraft/vtail_rcv2/` does
        exactly that: it carries a full per-part manifest and packs against it,
        which supersedes — rather than adds to — the four lumped rows here.

        The lumped form is the right fidelity for an aircraft whose equipment is
        a declared budget rather than a chosen parts list: three envelopes and a
        stack length, all read off the spec sheet.
        """
        env, clr = self.COMPONENT_ENVELOPES, self.POD_WALL_CLEARANCE
        batt = env["battery"]
        w_in, h_in = p["w"] - 2 * clr, p["h"] - 2 * clr
        opti.subject_to(w_in >= batt["width"] + 0.004)
        opti.subject_to(h_in >= batt["height"] + 0.004)
        # battery (its CG is x_battery) stays inside the bay with end margins
        half = batt["length"] / 2
        opti.subject_to(dv["x_battery"] - half >= p["bay_start"] + 0.003)
        opti.subject_to(dv["x_battery"] + half <= p["bay_end"] - 0.003)
        opti.subject_to(dv["pod_bay"] >= batt["length"] + 0.050)  # travel + leads
        # full stack must fit in bay + cone root
        opti.subject_to(
            dv["pod_bay"] + p["tail_len"]
            >= batt["length"] + env["esc"]["length"] + env["fc_gps"]["length"] + 0.06
        )

    def structure_constraints(self, opti, dv, weight_n) -> None:
        """Spar sizing constraints at n = 5 g limit load (MODEL_DETAILS 1.3)."""
        from planeopt import structures

        n_lim = 5.0
        w = self._wing(dv)
        semi = w["semi"]
        inner = w["eta_break"] * semi  # carry-through / inner spar run
        m_center = structures.semispan_root_moment(weight_n, n_lim, semi)
        structures.spar_constraints(
            opti, dv["spar_od_center"], dv["spar_wall_center"], inner, m_center
        )
        # outer segment: lift outboard of the joint (area fraction), centroid arm
        # 0.424 x outer length. Areas come from the panel list, so the split
        # follows the break station instead of assuming equal thirds.
        outer = semi - inner
        n_in = self.WING_STATIONS_INNER
        s_half = sum(w["areas"])
        f_outer = sum(w["areas"][n_in:]) / s_half
        m_outer = n_lim * (weight_n / 2) * f_outer * 0.424 * outer
        structures.spar_constraints(
            opti, dv["spar_od_outer"], dv["spar_wall_outer"], 0.85 * outer, m_outer
        )
        # outer spar must socket into the center-spar joiner
        opti.subject_to(dv["spar_od_outer"] <= dv["spar_od_center"])

    def geometry(self, dv=None) -> asb.Airplane:
        """dv=None -> the fixed v1.2 spec design; else the parametric architecture
        (works with floats or Opti symbolics — no branching on dv *values*)."""
        wing_af = asb.Airfoil(self.wing_airfoil)
        naca0009 = asb.Airfoil("naca0009")

        parametric = dv is not None
        if dv is None:
            dv = {}
        dv = self.DV_DEFAULTS | dv
        # Parametric designs ride the v4 wing (superellipse chord curve, chosen
        # LE convention, curve or two-panel dihedral — section 9). The dv=None
        # fixture keeps the frozen v1.2 spec wing forever.
        if parametric:
            w = self._wing(dv)
            chords, le_x, ys, zs = w["chords"], w["le_x"], w["ys"], w["zs"]
            # washout linear in arc fraction, zero at the root
            twists = [dv["washout_tip"] * eta for eta in w["etas"]]
        else:
            chords, twists = SPEC_WING_CHORDS, SPEC_WING_TWISTS
            le_x = [0.0] * len(chords)  # spec wing: straight LE
            ys, zs = [0.0], [0.0]
            for width, ang in SPEC_WING_PANELS:
                ys.append(ys[-1] + width * np.cosd(ang))
                zs.append(zs[-1] + width * np.sind(ang))

        wing = asb.Wing(
            name="wing",
            symmetric=True,
            xsecs=[
                asb.WingXSec(
                    xyz_le=[le_x[k], ys[k], zs[k]], chord=chords[k],
                    twist=twists[k], airfoil=wing_af,
                )
                for k in range(len(chords))
            ],
        ).translate([WING_X_LE, 0, 0])

        # winglet: separate Wing rooted at the tip (parametric designs only —
        # the v1.2 spec fixture has none). Separate so the Schrenk stall
        # stations, dihedral proxy, and Wing.span() of the main wing stay clean;
        # LiftingLine picks up the nonplanar induced benefit either way
        # (verified against VLM, MODEL_DETAILS 3.6).
        #
        # This surface is where the in-loop lifting-line went NEGATIVE on
        # 2026-08-01 — at 86 degrees of cant it contributed about -0.93 N and a
        # solve rode that to 222 min of endurance at an L/D of 889. The cause is
        # not the station count here: it is an unregularized vortex core
        # (`aero.LL_VORTEX_CORE_RADIUS`), and adding stations was tried first,
        # fixed the sign, and produced a NaN instead. FINDINGS section 18.
        winglet = None
        if self.winglet and parametric:
            c_tip = chords[-1]
            wl_cr = c_tip * dv["wl_cr"]
            wl_ct = wl_cr * dv["wl_taper"]
            # root TE flush with the wing-tip TE (which the LE shear has moved),
            # tip raked back 25% of length
            x0 = WING_X_LE + le_x[-1] + c_tip - wl_cr
            dy = dv["wl_len"] * np.cosd(dv["wl_cant"])
            dz = dv["wl_len"] * np.sind(dv["wl_cant"])
            winglet = asb.Wing(
                name="winglet",
                symmetric=True,
                xsecs=[
                    asb.WingXSec(
                        xyz_le=[x0, ys[-1], zs[-1]], chord=wl_cr,
                        twist=dv["wl_toe"], airfoil=wing_af,
                    ),
                    asb.WingXSec(
                        xyz_le=[x0 + 0.25 * dv["wl_len"], ys[-1] + dy, zs[-1] + dz],
                        chord=wl_ct, twist=dv["wl_toe"], airfoil=wing_af,
                    ),
                ],
            )

        c_mean = wing.area() / wing.span()
        if parametric:
            # Tail placed off the wing's TRUE quarter-chord AC, computed from the
            # panels themselves. With a straight LE the old 0.25*c_mean proxy was
            # close; once le_shear can sweep the planform the AC moves aft with
            # it, and a tail hung off the root LE would collect moment arm the
            # boom never pays for (section 9.1).
            _, x_ac_local = geometry.mac_and_ac(w["widths"], chords, le_x)
            tails = self._tail_wings(dv, WING_X_LE + x_ac_local)
        else:
            # frozen v1.2 spec V-tail (dv=None fixture — validation continuity;
            # keeps the pre-section-8 root-LE formula, so M1 numbers never move)
            ruddervator = asb.ControlSurface(
                name="ruddervator", symmetric=True, deflection=0, hinge_point=0.73
            )
            tails = [
                asb.Wing(
                    name="vtail",
                    symmetric=True,
                    xsecs=[
                        asb.WingXSec(
                            xyz_le=[0, 0, 0], chord=0.150, twist=0,
                            airfoil=naca0009, control_surfaces=[ruddervator],
                        ),
                        asb.WingXSec(
                            xyz_le=[0.040, 0.320 * np.cosd(38), 0.320 * np.sind(38)],
                            chord=0.110, twist=0, airfoil=naca0009,
                        ),
                    ],
                ).translate([WING_X_LE + 0.25 * c_mean + TAIL_ARM - 0.25 * 0.131, 0, 0])
            ]

        return asb.Airplane(
            name=self.name,
            wings=[wing] + tails + ([winglet] if winglet is not None else []),
            **wing_reference(wing),
        )

    def _tail_wings(self, d: dict, x_ac_wing) -> list:
        """Tail surfaces for the current tail_type (MODEL_DETAILS section 8).

        Per-dimension variables (tail_scale retired). The pitch surface's AC is
        placed exactly tail_arm behind the WING's AC (`x_ac_wing`, an absolute
        station) including the tail's own sweep offset — so neither surface can
        buy moment arm the boom-length accounting does not pay for. Symbolic-safe:
        branches only on self.tail_type (a plain string), never on dv values."""
        naca0009 = asb.Airfoil("naca0009")
        ac_x = x_ac_wing + d["tail_arm"]
        semi = d["t_span"] / 2
        c_r, c_t = d["t_c_root"], d["t_c_root"] * d["t_taper"]
        mac, s_mac = self._trapezoid(d["t_c_root"], d["t_taper"], semi)
        x_le_root = ac_x - s_mac * np.tand(d["t_sweep"]) - 0.25 * mac
        pitch_cs = asb.ControlSurface(
            name=self.pitch_control_name, symmetric=True, deflection=0,
            hinge_point=1 - d["cs_frac"],  # chord fraction free (0.2-0.4)
        )

        if self.tail_type == "vtail":
            gamma = d["t_dihedral"]
            return [
                asb.Wing(
                    name="vtail",
                    symmetric=True,
                    xsecs=[
                        asb.WingXSec(
                            xyz_le=[0, 0, 0], chord=c_r, twist=0,
                            airfoil=naca0009, control_surfaces=[pitch_cs],
                        ),
                        asb.WingXSec(
                            xyz_le=[
                                semi * np.tand(d["t_sweep"]),
                                semi * np.cosd(gamma),
                                semi * np.sind(gamma),
                            ],
                            chord=c_t, twist=0, airfoil=naca0009,
                        ),
                    ],
                ).translate([x_le_root, 0, 0])
            ]

        # conventional / T-tail: flat hstab + centerline fin. The T-tail mounts
        # the hstab at the fin tip (z offset); the mount itself is priced as a
        # declared mass (TTAIL_FIN_MOUNT_KG), not modeled structurally.
        z_stab = d["fin_height"] if self.tail_type == "ttail" else 0.0
        hstab = asb.Wing(
            name="hstab",
            symmetric=True,
            xsecs=[
                asb.WingXSec(
                    xyz_le=[0, 0, 0], chord=c_r, twist=0,
                    airfoil=naca0009, control_surfaces=[pitch_cs],
                ),
                asb.WingXSec(
                    xyz_le=[semi * np.tand(d["t_sweep"]), semi, 0],
                    chord=c_t, twist=0, airfoil=naca0009,
                ),
            ],
        ).translate([x_le_root, 0, z_stab])
        h = d["fin_height"]
        f_mac, f_s_mac = self._trapezoid(d["fin_c_root"], d["fin_taper"], h)
        fin_x_le = ac_x - f_s_mac * np.tand(d["fin_sweep"]) - 0.25 * f_mac
        fin = asb.Wing(
            name="fin",
            symmetric=False,
            xsecs=[
                asb.WingXSec(
                    xyz_le=[0, 0, 0], chord=d["fin_c_root"], twist=0, airfoil=naca0009
                ),
                asb.WingXSec(
                    xyz_le=[h * np.tand(d["fin_sweep"]), 0, h],
                    chord=d["fin_c_root"] * d["fin_taper"], twist=0, airfoil=naca0009,
                ),
            ],
        ).translate([fin_x_le, 0, 0])
        return [hstab, fin]

    def fixed_equipment(self, dv: dict | None = None) -> list[PointMass]:
        # Stations from the spec's station map; battery station and tail-group
        # stations follow the design vector (balance + tail-arm variables).
        # ESC/FC ride the pod as length fractions (spec: 0.230/0.585, 0.300/0.585)
        # so the stack moves with a stretched or shrunk loft.
        d = self.DV_DEFAULTS | (dv or {})
        p = self.pod_dims(d)
        x_tail = WING_X_LE + 0.25 * 0.201 + d["tail_arm"]  # ~tail AC station
        # motor rides the declared mount: boom tip aft of the tail (pusher) or
        # inside the pod nose (puller) — the biggest CG lever the study moves.
        # The dv=None fixture stays the frozen spec pusher regardless of the
        # parametric default (M1 validation continuity).
        # PULLER: the can's mid-length, aft of the bulkhead the nose can
        # actually hold it behind (`nose_split`). This was a flat
        # `nose_tip + 0.02` — a station where the champion's pod is 39.9 mm
        # wide, i.e. a place a 42 mm motor cannot be. The literal predates any
        # check that the motor fits at all, and once the pod stopped being a
        # frozen 585 mm prism it stopped being even approximately right: at the
        # 2026-08-05 champion the can's real CG is **41 mm further aft**, which
        # on a 190 g motor+prop group is ~4 mm of aircraft CG on a design whose
        # `x_battery` is pinned at its aft limit with SM exactly on its floor.
        # It moves CG AFT, i.e. in the direction this design has been starved
        # of. Two stations for one motor is the defect; there is now one.
        mount = self.motor_mount if dv is not None else "pusher"
        x_motor = x_tail + 0.08 if mount == "pusher" else self.nose_split(d)["x_motor"]
        # The dv=None fixture is the frozen v1.2 spec design, which carries an
        # 11 in prop: it keeps the literal 190 g so M1 validation continuity
        # survives whatever the prop study is currently pointed at. Parametric
        # designs pay for the diameter they picked.
        motor_prop_kg = (
            0.190 if dv is None else self.MOTOR_MASS_KG + self.prop_assembly_mass_kg()
        )
        return [
            PointMass("battery", 0.430, d["x_battery"]),  # inside the lofted bay
            PointMass("motor_prop", motor_prop_kg, x_motor),
            PointMass("esc_wiring", 0.080, p["nose_tip"] + 0.3932 * p["length"]),
            PointMass("servos_aileron", 0.024, 0.470),  # in-wing
            PointMass("servos_tail", 0.024, x_tail),  # tail root block (2 micro servos, any type)
            PointMass("fc_gps_rx", 0.060, p["nose_tip"] + 0.5128 * p["length"]),
            PointMass("hardware_misc", 0.050, 0.450),
        ]

    def structure_extras(self, dv: dict | None = None) -> list[PointMass]:
        """Spar mass from the sizing variables, boom from tail arm, ballast from
        its variable, pod frozen (MODEL_DETAILS 1.1/1.3)."""
        from planeopt import structures

        d = self.DV_DEFAULTS | (dv or {})
        w = self._wing(d)
        inner = w["eta_break"] * w["semi"]  # carry-through half-length
        outer = w["semi"] - inner
        spar_mass = (
            structures.tube_mass(d["spar_od_center"], d["spar_wall_center"], 2 * inner)
            + 2 * structures.tube_mass(d["spar_od_outer"], d["spar_wall_outer"], 0.85 * outer)
            + 0.035  # root V-joint + center-outer joiner blocks + pins
        )
        if self.wing_dihedral_form != "curve":
            # One spar joint per side, where the two panels meet at an angle.
            # This is the price of the kink: the v3 curve bought its smoothness
            # by having no interior dihedral break, and the two-panel form only
            # earns its place in the study if it carries the joint it needs.
            spar_mass = spar_mass + 2 * self.DIHEDRAL_JOINER_KG
        x_spar = WING_X_LE + 0.30 * d["c_root"]
        extras = [PointMass("wing_spars_joiners", spar_mass, x_spar)]

        # --- fuselage group (section 7): frozen numbers for the spec fixture,
        # loft-driven for parametric designs ---
        if dv is None:
            extras += [
                PointMass("boom", 0.056 * (d["tail_arm"] + 0.05), 0.583 + (d["tail_arm"] + 0.05) / 2),
                PointMass("pod", 0.250, 0.300),  # printed pod incl. hatch (frozen)
                PointMass("nose_ballast", d["ballast_kg"], 0.015),
            ]
        else:
            p = self.pod_dims(d)
            x_tail = WING_X_LE + 0.25 * 0.201 + d["tail_arm"]
            swet = self.fuselage_lofts(dv)[0].area_wetted()
            # k_skin x Swet + overhead, calibrated to reproduce the frozen 250 g
            # at the spec loft (Swet 0.1365 m2) — same uncalibrated caveat as wings
            extras.append(
                PointMass("pod", 1.465 * swet + 0.050, p["nose_tip"] + 0.51 * p["length"])
            )
            if self.tail_type == "ttail":
                # stab-on-fin mount penalty (declared, MODEL_DETAILS section 8)
                extras.append(PointMass("ttail_fin_mount", self.TTAIL_FIN_MOUNT_KG, x_tail))
            if self.fuselage_topology == "pod_boom":
                # boom spans pod tail cap -> tail block (+50 mm sockets); its
                # length is an outcome of tail_arm and the loft, not a constant
                pod_end = p["bay_end"] + p["tail_len"]
                boom_len = (x_tail - pod_end) + 0.05
                extras.append(
                    PointMass("boom", 0.056 * boom_len, (pod_end + x_tail) / 2)  # 12x10 CF g/m
                )
            else:
                # integrated: printed cone replaces the boom; an internal 8 mm CF
                # stiffener keeps the printed tail credible at this fidelity
                stiff = structures.tube_mass(0.008, 0.0007, p["tail_len"])
                extras.append(
                    PointMass("tail_stiffener", stiff, p["bay_end"] + p["tail_len"] / 2)
                )
            # ballast rides the (possibly stretched) nose tip
            extras.append(PointMass("nose_ballast", d["ballast_kg"], p["nose_tip"] + 0.015))
        if self.winglet and dv is not None:
            # tip sockets + pins, ~8 g per side (printed surface mass itself
            # comes from the winglet ConstructionProfile via massmodel)
            extras.append(PointMass("winglet_joiners", 0.016, x_spar))
        return extras

    _BOOM_BODY = {
        "name": "boom", "wetted_area_m2": 0.0245, "length_m": 0.650,
        "form_factor": 1.10, "volume_m3": 7.3e-5, "munk_factor": 0.95,
    }

    def parasite_bodies(self, dv: dict | None = None) -> list[dict]:
        """dv=None -> the frozen M1 baseline numbers (validation continuity;
        the 0.183 m2 pod assumed an untapered prism). Parametric designs use the
        loft's own integrals — symbolic-safe, FF from fineness (section 7)."""
        from planeopt import fuselage

        if dv is None:
            # pod: ~68x88 mm rounded rect x 585 mm; boom: 12 mm x ~650 mm exposed
            return [
                {"name": "pod", "wetted_area_m2": 0.183, "length_m": 0.585,
                 "form_factor": 1.25, "volume_m3": 0.00263, "munk_factor": 0.9},
                dict(self._BOOM_BODY),
            ]
        d = self.DV_DEFAULTS | dv
        p = self.pod_dims(d)
        pod = fuselage.body_dict(self._pod_loft(d), p["length"], p["w"], p["h"])
        # puller slipstream scrubs the pod: declared drag factor (MODEL_DETAILS 2.4)
        pod["form_factor"] = pod["form_factor"] * self.MOUNT_EFFECTS[self.motor_mount]["pod_drag_factor"]
        # afterbody separation + base pressure (MODEL_DETAILS 7.3). An ADDITIVE
        # drag area rather than a factor on the form factor: it is not a
        # skin-friction effect and must not be scaled by the slipstream scrub
        # above or by the excrescence factor in `aero.body_cd0`. Until this
        # existed the buildup could not see the boat-tail at all, and the
        # optimizer shortened it until a geometric floor stopped it.
        pod |= fuselage.afterbody_terms(p["d_eq"], p["tail_len"], p["r_cap"])
        bodies = [pod]
        if self.fuselage_topology == "pod_boom":
            x_tail = WING_X_LE + 0.25 * 0.201 + d["tail_arm"]
            bodies.append(
                fuselage.boom_body(
                    x_tail - (p["bay_end"] + p["tail_len"]), od=self.BOOM_OD_M
                )
            )
        return bodies

    def design_brief(self, dv: dict | None = None, shadow_per_g=None) -> dict:
        """Designer-facing numbers for the CAD round-trip (report/brief.py).
        Everything here derives from declared data + the champion design vector."""
        d = self.DV_DEFAULTS | (dv or {})
        p = self.pod_dims(d)
        env, clr = self.COMPONENT_ENVELOPES, self.POD_WALL_CLEARANCE
        batt = env["battery"]
        d_eq = p["d_eq"]
        half = batt["length"] / 2
        x_tail = WING_X_LE + 0.25 * 0.201 + d["tail_arm"]
        pod_end = p["bay_end"] + p["tail_len"]
        split = self.nose_split(d)
        mm = _mm

        brief = {
            "Cross-section (front view)": {
                "inner floor (battery + 4 mm play)": f"{mm(batt['width'] + 0.004)} W x {mm(batt['height'] + 0.004)} H",
                "wall + foam liner allowance, per side": mm(clr),
                "champion outer section": f"{mm(p['w'])} W x {mm(p['h'])} H (rounded rectangle)",
            },
            "Length budget (champion optimum)": {
                "nose (elliptical, floor 1.0 x d_eq)": f"{mm(d['pod_nose'])} (floor {mm(1.0 * d_eq)})",
                "equipment bay (constant section)": mm(d["pod_bay"]),
                "boat-tail (floor 1.8 x d_eq)": f"{mm(p['tail_len'])} (floor {mm(1.8 * d_eq)})",
                "overall pod": mm(p["length"]),
                "fineness (L / d_eq)": (
                    f"{p['length'] / d_eq:.2f}"
                    + (f" (model-validity ceiling {self.fineness_max:.0f})"
                       if self.fuselage_topology == "pod_boom" else "")
                ),
            },
            "Nose — what is printed pod and what is NOSECONE": (
                {
                    "note": (
                        "The loft above is the OUTER MOULD LINE — the shape the air "
                        "sees, which is the pod and the nosecone together. It runs to "
                        "a point and nothing builds that. The pod's front is a "
                        "bulkhead with a hole for the motor; the nosecone is a "
                        "separate printed part that covers the motor and fairs out to "
                        "the spinner. The split is derived, not chosen: it is the one "
                        "station where the interior first clears the can."
                    ),
                    "motor (declared envelope)": (
                        f"{mm(self.COMPONENT_ENVELOPES['motor']['diameter'])} dia x "
                        f"{mm(self.COMPONENT_ENVELOPES['motor']['length'])} long"
                    ),
                    "NOSECONE — fairing, nose tip to bulkhead": (
                        f"{mm(split['cone_len'])} long, station "
                        f"{mm(p['nose_tip'])} to {mm(split['x_face'])}"
                    ),
                    "BULKHEAD — pod front face": (
                        f"{mm(split['face_w'])} W x {mm(split['face_h'])} H outer "
                        f"(wall {self.POD_WALL_CLEARANCE * 1000:.1f} mm per side), with a "
                        f"{mm(split['opening'])} circular opening — the can's own diameter"
                    ),
                    "POD — bulkhead aft": f"station {mm(split['x_face'])} onward",
                    "motor bay (bulkhead to bay start)": (
                        f"{mm(split['usable_nose'])} available for a "
                        f"{mm(self.COMPONENT_ENVELOPES['motor']['length'])} can"
                    ),
                    "motor CG rides at": mm(split["x_motor"]),
                    "nosecone mass": (
                        "already inside the pod mass — the mass model integrates the "
                        "whole loft's wetted area, so nothing is added or lost by "
                        "printing it as two parts"
                    ),
                }
                if self.motor_mount == "puller"
                else {"note": "pusher mount — the motor is at the boom tip, not the nose"}
            ),
            "Balance — battery must reach these stations": {
                "bay interior spans": f"{mm(p['bay_start'])} to {mm(p['bay_end'])} aft of nose datum",
                "battery CG window (3 mm end margins)": f"{mm(p['bay_start'] + 0.003 + half)} to {mm(p['bay_end'] - 0.003 - half)}",
                "champion battery CG": mm(d["x_battery"]),
            },
            "Fixed interfaces": {
                "wing saddle: full-section bay must span": (
                    f"{mm(WING_X_LE - 0.010)} to {mm(WING_X_LE + self.SADDLE_CHORD_FRAC * d['c_root'])}"
                    f" (LE - 10 mm to {self.SADDLE_CHORD_FRAC:.0%} root chord); champion bay"
                    f" {mm(p['bay_start'])} to {mm(p['bay_end'])}"
                ),
                "pod top embeds into wing root plane": mm(self.SADDLE_EMBED),
                "boom socket at tail cap (pod-boom topology)": (
                    f"{mm(self.BOOM_OD_M)} OD at station {mm(pod_end)}"
                    f" — the cap IS this socket ({self.BOOM_OD_M / d_eq:.3f} x d_eq)"
                ),
                "tail block station (champion tail arm)": mm(x_tail),
                "ESC / FC+GPS stack lengths": f"{mm(env['esc']['length'])} / {mm(env['fc_gps']['length'])}",
            },
        }
        if shadow_per_g is not None:
            g_per_swet = 1.465 * 1000  # pod skin model: grams per m2 wetted
            brief["Deviation prices (mass route only — drag adds on top)"] = {
                "+0.01 m2 wetted area": f"{abs(shadow_per_g) * g_per_swet * 0.01:.2f} objective units",
                "+100 g anywhere": f"{abs(shadow_per_g) * 100:.2f} objective units",
            }
        return brief

    def powertrain(self) -> PowertrainConfig:
        prop = self.PROP_CANDIDATES[self.prop_choice]
        diameter_in = prop["diameter_in"]
        if diameter_in > self.prop_diameter_max_in + 1e-9:
            # Loudly, not quietly: a candidate past the declared airframe limit
            # would otherwise win a study and be adopted as a champion nobody
            # agreed could be built.
            raise ValueError(
                f"prop candidate {self.prop_choice!r} is {diameter_in:g} in, past this "
                f"airframe's declared prop_diameter_max_in = {self.prop_diameter_max_in:g}. "
                "Raise the declared limit deliberately, or drop the candidate."
            )
        return PowertrainConfig(
            motor=MotorConfig(
                name="D3548-900kv",
                kv_rpm_per_volt=900,
                # vendor data, uncalibrated (MODEL_DETAILS.md 2.3) — no measurement path
                resistance_ohm=0.025,
                no_load_current_a=1.8,
                max_current_a=55,
            ),
            prop=PropConfig(
                name=prop["name"],
                # per candidate now: the folding tables span 9-16 in, so diameter
                # is no longer one constant. Falls back to the class value.
                diameter_m=prop.get("diameter_in", self.PROP_DIAMETER_M / 0.0254) * 0.0254,
                pitch_m=prop["pitch_in"] * 0.0254,
                proxy_table=prop["proxy_table"],
                # blade knockdown x declared mount installation derate
                # (pusher-in-wake, MODEL_DETAILS 2.4) — composed multiplicatively.
                # A candidate backed by MEASURED folding data declares 1.00: the
                # folding penalty is already in the measurement, and applying the
                # proxy derate on top would charge it twice.
                folding_derate=(
                    prop.get("blade_derate", self.PROP_FOLDING_DERATE)
                    * self.MOUNT_EFFECTS[self.motor_mount]["prop_eta_derate"]
                ),
            ),
            battery=BatteryConfig(capacity_ah=4.0, v_nominal=14.8, usable_fraction=0.80),
            esc_efficiency=0.95,
            esc_continuous_current_a=40,
            avionics_power_w=3.0,
        )

    def manufacturing(self, dv: dict | None = None, auw_kg: float | None = None) -> dict:
        """Framework hook (report/manufacturing): architecture-specific build data.

        Sections map to either {label: value} rows or a list of uniform dicts
        (rendered as a table AND written as its own CSV). Everything here mirrors
        the models that actually sized the parts — `structure_constraints` for the
        spars, the mass model for the boom — so the cut list cannot disagree with
        what was optimized.
        """
        from planeopt import structures

        d = self.DV_DEFAULTS | (dv or {})
        w = self._wing(d)
        semi = w["semi"]
        inner = w["eta_break"] * semi  # carry-through run, per side
        outer = semi - inner
        weight_n = (auw_kg if auw_kg else 1.8) * 9.81
        n_lim = 5.0

        # identical decomposition to structure_constraints(), so the reported
        # margins are the ones the optimizer actually held
        m_center = structures.semispan_root_moment(weight_n, n_lim, semi)
        f_outer = sum(w["areas"][self.WING_STATIONS_INNER:]) / sum(w["areas"])
        m_outer = n_lim * (weight_n / 2) * f_outer * 0.424 * outer

        centre = structures.spar_report(
            d["spar_od_center"], d["spar_wall_center"], inner, m_center
        )
        # the constraint sizes ONE cantilever half; the part is a single tube
        # through the centre, so the stock length is both halves
        centre_stock = round(2 * inner * 1000, 1)
        tip = structures.spar_report(
            d["spar_od_outer"], d["spar_wall_outer"], 0.85 * outer, m_outer
        )

        spars = [
            dict(part="centre carry-through", qty=1, **centre, stock_length_mm=centre_stock),
            dict(part="outer panel", qty=2, **tip, stock_length_mm=tip["length_mm"]),
        ]

        x_spar = WING_X_LE + 0.30 * d["c_root"]
        p = self.pod_dims(d)
        x_tail = WING_X_LE + 0.25 * 0.201 + d["tail_arm"]
        pod_end = p["bay_end"] + p["tail_len"]
        boom_len = (x_tail - pod_end) + 0.05  # + sockets, as the mass model has it

        stock = [
            {"item": "CF tube, centre spar", "spec":
             f"{centre['od_mm']:.1f} x {centre['wall_mm']:.2f} mm wall",
             "length_mm": centre_stock, "qty": 1},
            {"item": "CF tube, outer spar", "spec":
             f"{tip['od_mm']:.1f} x {tip['wall_mm']:.2f} mm wall",
             "length_mm": tip["length_mm"], "qty": 2},
        ]
        if self.fuselage_topology == "pod_boom":
            stock.append({"item": "CF boom tube", "spec": "12 x 10 mm (1 mm wall)",
                          "length_mm": round(boom_len * 1000, 1), "qty": 1})
        if self.wing_dihedral_form == "polyhedral2":
            stock.append({"item": "spar joiner block, at the dihedral break",
                          "spec": f"{self.DIHEDRAL_JOINER_KG * 1000:.0f} g each",
                          "length_mm": "", "qty": 2})

        mm = _mm
        throw_deg = float(self.trim_deflection_limit_deg(dv))
        c_cs = d["cs_frac"] * d["t_c_root"] * (1 + d["t_taper"]) / 2
        # The nosecone is a SEPARATE PRINTED PART and was on no parts list: the
        # loft is the outer mould line, so a builder reading these artifacts saw
        # one pointed body and no cut station (`nose_split`).
        nose = {}
        if self.motor_mount == "puller":
            split = self.nose_split(d)
            motor = self.COMPONENT_ENVELOPES["motor"]
            nose = {
                "Nose parts (the loft is the outer mould line, not one part)": {
                    "nosecone — removable fairing over the motor": (
                        f"{mm(split['cone_len'])} long, nose tip to bulkhead "
                        f"(station {mm(p['nose_tip'])} to {mm(split['x_face'])}); "
                        f"mates to a {mm(split['face_w'])} x {mm(split['face_h'])} face"
                    ),
                    "pod front bulkhead": (
                        f"{mm(split['face_w'])} x {mm(split['face_h'])} section, "
                        f"circular opening {mm(split['opening'])} = the can's own "
                        f"diameter (add print clearance to taste — the model sizes "
                        f"the structure, not the fit), wall "
                        f"{self.POD_WALL_CLEARANCE * 1000:.1f} mm per side"
                    ),
                    "motor bay depth, bulkhead to bay start": (
                        f"{mm(split['usable_nose'])} for a {mm(motor['length'])} can"
                    ),
                    "print note": (
                        "the cone is a fairing, not structure — the motor mount takes "
                        "its load into the bulkhead, and the model charges the cone's "
                        "skin through the pod's own wetted-area mass term"
                    ),
                }
            }
        return {
            "Spars (sized at 5 g limit load)": spars,
            "Stock list": stock,
            **nose,
            "Spar and joint stations": {
                "reading the spar margins": (
                    f"0% means the constraint is ACTIVE — the optimizer sized the tube "
                    f"exactly to its limit, which is the expected outcome, not a warning. "
                    f"The {structures.SAFETY_FACTOR:.0f}x safety factor is already inside "
                    f"the {structures.SIGMA_ALLOW / 1e6:.0f} MPa allowable, so the quoted "
                    f"allowable is {structures.SIGMA_ALLOW / structures.SAFETY_FACTOR / 1e6:.0f} MPa."
                ),
                "load case": f"{n_lim:.0f} g limit, elliptical lift, no inertia relief",
                "spar line, aft of nose datum": mm(x_spar),
                "as a fraction of root chord": "30%",
                "wing joint (centre spar ends, outer begins)":
                    f"{mm(inner)} from centreline (eta = {float(w['eta_break']):.3f})",
                "semi-span": mm(semi),
                "dihedral form": self.wing_dihedral_form,
                "spar hole must clear": f"{self.SPAR_DEPTH_FRACTION:.0%} of section thickness",
            },
            "Control throws": {
                "pitch surface": self.pitch_control_name,
                "control chord (mean)": mm(c_cs),
                "available TE throw (linkage)": f"+/- {mm(self.TAIL_THROW_TE_M)}",
                "trim may use": f"{self.TRIM_THROW_FRACTION:.0%} of it "
                                f"(= +/- {throw_deg:.1f} deg)",
                "as-trimmed deflection": "see report.html / run.json",
            },
        }

    def construction(self) -> dict[str, ConstructionProfile]:
        # every surface any tail type can generate has a profile — massmodel
        # maps by wing name, so the mapping must cover the whole declared list
        return {
            "wing": LWPLA_A1,
            "vtail": LWPLA_A1_TAIL,
            "hstab": LWPLA_A1_TAIL,
            "fin": LWPLA_A1_FIN,
            "winglet": LWPLA_A1_WINGLET,
        }


AIRCRAFT = VTailSample()
