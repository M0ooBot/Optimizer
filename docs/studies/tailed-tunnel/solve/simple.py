"""Simple aircraft for validation: rectangular wing and tail, V-tails, twin fins."""
import aerosandbox as asb

from aircraft import State

STATE = State(20., 1.225, 1.5e-5, (.05, 0., 0.))
CHORD, HALF = .2, .6              # wing, aspect ratio 6
TAIL_CHORD, TAIL_HALF = .12, .24  # tail, aspect ratio 4


def rectangle(name, chord, half, le=(0., 0., 0.), twist=0., foil="naca0012", direction=(0, 1, 0), symmetric=True):
    end = [p + half * d for p, d in zip(le, direction)]
    return asb.Wing(name=name, symmetric=symmetric, xsecs=[
        asb.WingXSec(xyz_le=p, chord=chord, twist=twist, airfoil=asb.Airfoil(foil)) for p in (le, end)])


def aircraft(*wings, state=STATE):
    return asb.Airplane(name="simple", wings=list(wings), xyz_ref=state.moment_point_m,
                        s_ref=2 * CHORD * HALF, c_ref=CHORD, b_ref=2 * HALF)


def wing(**changes):
    return rectangle("wing", **{**dict(chord=CHORD, half=HALF, foil="naca2412"), **changes})


def tail(x=.8, z=.05, **changes):
    return rectangle("tail", **{**dict(chord=TAIL_CHORD, half=TAIL_HALF, le=(x, 0., z), twist=-2.), **changes})
