
"""Synthetic UTC/QPC evidence. No platform clocks or attached processes are read."""
import unittest

from host_clock import HostClockHold, NS, verify_acquisition, verify_callback

EPOCH = "a" * 64
FREQUENCY = 10_000_000
ORIGIN = 1_000 * NS
QPC0 = 20_000_000
POLICY = {"epoch": EPOCH, "qpc_frequency_hz": FREQUENCY}


def point(ns, qpc=None, *, after=None, epoch=EPOCH):
    tick = QPC0 + (ns * FREQUENCY // NS if qpc is None else qpc)
    return {"epoch": epoch, "utc_ns": ORIGIN + ns,
            "qpc_before_ticks": tick, "qpc_after_ticks": tick if after is None else QPC0 + after}


def acquired(*, marker=NS, first=None, last=None, policy=POLICY):
    return verify_acquisition(first if first is not None else point(0),
                              last if last is not None else point(2*NS),
                              reserved_utc_ns=ORIGIN + marker, policy=policy)


class HostClockTests(unittest.TestCase):
    def test_normal_sequence_uses_same_verified_anchor(self):
        anchor = acquired()
        for elapsed in (28, 49, 58, 59):
            anchor = verify_callback(anchor, point(elapsed*NS), absolute_cutoff_utc_ns=ORIGIN + 70*NS)
        self.assertEqual(anchor.reserved_utc_ns, ORIGIN + NS)
        self.assertEqual(len(anchor.points), 6)

    def test_sol_hostile_clock_disagreement(self):
        with self.assertRaisesRegex(HostClockHold, "elapsed times disagree"):
            acquired(last=point(321*NS, 22*FREQUENCY), marker=300*NS)
        with self.assertRaisesRegex(HostClockHold, "elapsed times disagree"):
            verify_callback(acquired(), point(33*NS, 81*FREQUENCY), absolute_cutoff_utc_ns=ORIGIN + 90*NS)

    def test_old_coherent_anchor_does_not_expand_elapsed_allowance(self):
        with self.assertRaisesRegex(HostClockHold, "QPC reached"):
            acquired(first=point(-300*NS, 0), last=point(0, 300*FREQUENCY), marker=0)
        with self.assertRaisesRegex(HostClockHold, "QPC reached"):
            verify_callback(acquired(), point(60*NS), absolute_cutoff_utc_ns=ORIGIN + 360*NS)

    def test_reserved_marker_must_be_inside_both_host_acquisition_samples(self):
        for marker in (-1, 2*NS+1):
            with self.subTest(marker=marker), self.assertRaisesRegex(HostClockHold, "marker UTC not enclosed"):
                acquired(marker=marker)

    def test_epoch_and_frequency_are_independently_pinned(self):
        other = "b" * 64
        with self.assertRaisesRegex(HostClockHold, "epoch changed"):
            acquired(last=point(2*NS, epoch=other))
        with self.assertRaisesRegex(HostClockHold, "epoch changed"):
            verify_callback(acquired(), point(3*NS, epoch=other), absolute_cutoff_utc_ns=ORIGIN + 90*NS)
        with self.assertRaisesRegex(HostClockHold, "frequency held"):
            acquired(policy={**POLICY, "qpc_frequency_hz": True})


    def test_absolute_utc_cutoff_is_strict_with_qpc_still_in_time(self):
        anchor = acquired(marker=0)
        with self.assertRaisesRegex(HostClockHold, "UTC reached"):
            verify_callback(anchor, point(5*NS, 5*FREQUENCY-1),
                            absolute_cutoff_utc_ns=ORIGIN + 5*NS)

    def test_absolute_cutoff_also_caps_qpc_from_original_lower_edge(self):
        anchor = acquired(marker=NS)
        with self.assertRaisesRegex(HostClockHold, "QPC reached"):
            verify_callback(anchor, point(4*NS - 100, 4*FREQUENCY-1, after=4*FREQUENCY),
                            absolute_cutoff_utc_ns=ORIGIN + 5*NS)
        accepted = verify_callback(anchor, point(4*NS - 100, 4*FREQUENCY-1),
                                   absolute_cutoff_utc_ns=ORIGIN + 5*NS)
        self.assertEqual(len(accepted.points), 3)

    def test_earlier_phase_relative_deadline_caps_long_absolute_cutoff(self):
        anchor = acquired()
        with self.assertRaisesRegex(HostClockHold, "QPC reached"):
            verify_callback(anchor, point(50*NS), absolute_cutoff_utc_ns=ORIGIN + 75*NS,
                            relative_limit_ns=50*NS)

    def test_exact_rate_and_one_total_representation_tick(self):
        for deviation in (-200_100, 200_100):
            acquired(marker=0, last=point(NS + deviation, FREQUENCY))
        for deviation in (-200_101, 200_101):
            with self.subTest(deviation=deviation), self.assertRaisesRegex(HostClockHold, "elapsed times disagree"):
                acquired(marker=0, last=point(NS + deviation, FREQUENCY))

    def test_adjacent_acceptable_pairs_cannot_pick_different_clock_rates(self):
        anchor = acquired(last=point(10*NS + 1_500_000, 10*FREQUENCY))
        with self.assertRaisesRegex(HostClockHold, "elapsed times disagree"):
            verify_callback(anchor, point(20*NS, 20*FREQUENCY), absolute_cutoff_utc_ns=ORIGIN + 70*NS)

    def test_consistent_nonzero_rate_reaches_later_callbacks(self):
        anchor = acquired(last=point(2*NS + 200_000, 2*FREQUENCY))
        for seconds in (8, 21, 59):
            anchor = verify_callback(anchor, point(seconds*NS + seconds*100_000, seconds*FREQUENCY),
                                     absolute_cutoff_utc_ns=ORIGIN + 70*NS)
        self.assertEqual(len(anchor.points), 5)

    def test_reordered_qpc_stale_wall_and_invalid_counter_are_held(self):
        anchor = acquired(last=point(2*NS, 2*FREQUENCY-1, after=2*FREQUENCY+1))
        bad = (point(3*NS, 2*FREQUENCY), point(2*NS, 3*FREQUENCY), point(3*NS, True),
               {**point(3*NS), "qpc_before_ticks": True})
        for row in bad:
            with self.subTest(row=row), self.assertRaises(HostClockHold):
                verify_callback(anchor, row, absolute_cutoff_utc_ns=ORIGIN + 70*NS)

    def test_non_decimal_tick_frequency_uses_exact_deadline_arithmetic(self):
        anchor = acquired(marker=0, last=point(NS, 3), policy={**POLICY, "qpc_frequency_hz": 3})
        edge = point(2*NS - 1, 6)
        with self.assertRaisesRegex(HostClockHold, "QPC reached"):
            verify_callback(anchor, edge, absolute_cutoff_utc_ns=ORIGIN + 2*NS)
        self.assertEqual(len(verify_callback(anchor, edge, absolute_cutoff_utc_ns=ORIGIN + 2*NS+1).points), 3)
