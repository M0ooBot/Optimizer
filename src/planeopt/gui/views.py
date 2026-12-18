"""Right-hand panes: one run in detail, or several side by side.

Both read run.json only (EXECUTION_PLAN M5) — no library calls, no re-solving,
so browsing is instant and works on runs produced by any earlier version.
"""

from __future__ import annotations

from html import escape
import json
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..fw_successor_flow_view import flow5_overview, read_flow5_evidence
from ..fw_successor_stability_view import (
    cruise_stability_overview, read_cruise_stability_evidence, read_saved_mission,
)
from . import fonts, runindex
from .installation import saved_installation_view
from .runindex import RunSummary


def _fmt(value, spec: str = ".3f", suffix: str = "") -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):{spec}}{suffix}"
    except (TypeError, ValueError):
        return str(value)


class Chip(QLabel):
    """A small pill for a constraint name."""

    def __init__(self, text: str, kind: str = "neutral") -> None:
        super().__init__(text)
        colors = {
            "active": ("#1f3a5f", "#8ab4f8"),
            "violated": ("#4a1f1f", "#f28b82"),
            # Amber: something the reader should look at that is NOT a failure —
            # a budget the model reports but does not enforce, a price the run
            # measured but did not adopt. Same reasoning as `.pinned` in the
            # HTML report: red chips beside real violations would read as real
            # violations.
            "advisory": ("#40320f", "#f0c469"),
            "neutral": ("#2a2a2e", "#c8c8cc"),
        }
        bg, fg = colors[kind]
        self.setStyleSheet(
            f"background:{bg}; color:{fg}; border-radius:9px;"
            "padding:2px 9px; font-size:11px;"
        )
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)


def _fixed_height(widget: QWidget) -> QWidget:
    """Never let this widget be compressed below the height its text needs.

    Inside a resizable QScrollArea, children with the default Preferred vertical
    policy are shrunk toward their minimum when the content is taller than the
    viewport — the text clips instead of the view scrolling. Fixing the vertical
    policy makes minimumSizeHint == sizeHint, so the scroll area scrolls.
    """
    widget.setSizePolicy(widget.sizePolicy().horizontalPolicy(), QSizePolicy.Fixed)
    return widget


class ChipRow(QWidget):
    """Chips left to right, wrapping onto another line when they run out of one.

    A QHBoxLayout cannot be narrower than the sum of its children, so a row of
    chips sets a hard MINIMUM WIDTH on everything above it. `vtail_rcv2` adopts
    five discrete studies and prices a sixth, and those six chips came to
    1051 px — against the 896 px the detail pane gets in a 1280-wide window. The
    whole pane then scrolled SIDEWAYS: not only the chips, but the metric grids
    and the notes, all of which fit perfectly well.

    Wrapping is the fix rather than eliding because a study chip is a VERDICT
    (`prop_choice: ancf_12x10`), and half of one is no use. Height therefore
    depends on width, which is why this reports `heightForWidth` and why
    `DetailView` re-measures the body on resize — a QScrollArea sizes its widget
    from `sizeHint` alone and would otherwise leave the last line clipped.
    """

    def __init__(self, top_margin: int = 0, spacing: int = 6) -> None:
        super().__init__()
        self._flow = _FlowLayout(self, spacing=spacing)
        self._flow.setContentsMargins(0, top_margin, 0, 0)
        policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def add(self, chip: QWidget) -> None:
        self._flow.addWidget(chip)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 — Qt's spelling
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 — Qt's spelling
        return self._flow.heightForWidth(width)

    def sizeHint(self) -> QSize:  # noqa: N802 — Qt's spelling
        return self._flow.sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 — Qt's spelling
        # One chip wide, one line tall. Deliberately NOT the sum: this number is
        # exactly what used to force the pane sideways.
        return self._flow.minimumSize()


class _FlowLayout(QLayout):
    """The wrapping layout behind `ChipRow` — Qt's own FlowLayout, in Python.

    Kept private because chips are the only thing in this app that wrap; if a
    second caller ever appears, promote it rather than copy it.
    """

    def __init__(self, parent: QWidget | None = None, spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: list = []
        self._spacing = spacing

    # --- the five methods QLayout requires a subclass to provide -----------
    def addItem(self, item) -> None:  # noqa: N802 — Qt's spelling
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802 — Qt's spelling
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):  # noqa: N802 — Qt's spelling
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):  # noqa: N802 — Qt's spelling
        return Qt.Orientations(0)

    # --- geometry ----------------------------------------------------------
    def hasHeightForWidth(self) -> bool:  # noqa: N802 — Qt's spelling
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 — Qt's spelling
        return self._lay_out(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 — Qt's spelling
        super().setGeometry(rect)
        self._lay_out(rect, apply=True)

    def sizeHint(self) -> QSize:  # noqa: N802 — Qt's spelling
        # The natural size is ONE line — what the row would like if the pane
        # were wide enough. `heightForWidth` is what reports the truth once a
        # width is known, and it is what the box layout above actually asks.
        margins = self.contentsMargins()
        width = sum(i.sizeHint().width() for i in self._items)
        width += self._spacing * max(0, len(self._items) - 1)
        height = max((i.sizeHint().height() for i in self._items), default=0)
        return QSize(width + margins.left() + margins.right(),
                     height + margins.top() + margins.bottom())

    def minimumSize(self) -> QSize:  # noqa: N802 — Qt's spelling
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(),
                            margins.top() + margins.bottom())

    def _lay_out(self, rect: QRect, *, apply: bool) -> int:
        """Place the chips, or just measure how tall doing so would be."""
        margins = self.contentsMargins()
        x = rect.x() + margins.left()
        y = rect.y() + margins.top()
        right = rect.right() - margins.right()
        line_height = 0
        for item in self._items:
            hint = item.sizeHint()
            # `line_height` is the "not the first chip on this line" test: the
            # first one is placed even when it does not fit, because dropping it
            # to the next line would leave the line empty and loop forever.
            if line_height and x + hint.width() - 1 > right:
                x = rect.x() + margins.left()
                y += line_height + self._spacing
                line_height = 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._spacing
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


class MetricGrid(QWidget):
    """Label/value pairs in two columns, values monospaced so they line up."""

    def __init__(self) -> None:
        super().__init__()
        _fixed_height(self)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(18)
        self._grid.setVerticalSpacing(6)
        self._row = 0

    def add(self, label: str, value: str, column: int = 0) -> None:
        name = QLabel(label)
        name.setStyleSheet("color:#9a9aa0; font-size:11px;")
        val = QLabel(value)
        val.setFont(fonts.mono())
        val.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row = self._row if column == 0 else self._row - 1
        self._grid.addWidget(name, row, column * 2)
        self._grid.addWidget(val, row, column * 2 + 1)
        if column == 0:
            self._row += 1


def _section(title: str) -> QLabel:
    label = QLabel(title.upper())
    label.setStyleSheet(
        "color:#7a7a80; font-size:10px; font-weight:600; letter-spacing:1px;"
        "margin-top:14px;"
    )
    return _fixed_height(label)


class DetailView(QScrollArea):
    """Everything worth knowing about one run, without opening the report."""

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self._body = QWidget()
        self.setWidget(self._body)
        self._layout = QVBoxLayout(self._body)
        self._layout.setContentsMargins(20, 16, 20, 20)
        self._layout.setSpacing(4)
        self.show_placeholder("Select a run to see its details.")

    def resizeEvent(self, event) -> None:  # noqa: N802 — Qt's spelling
        """Re-measure the body, because one of its children wraps.

        `setWidgetResizable(True)` gives the body the viewport's width and its
        own `sizeHint` height. That is right for every child whose height is
        fixed, and wrong for `ChipRow`, whose height depends on the width it is
        given — narrow the pane, a chip drops to a second line, and the extra
        line is drawn outside the body and clipped, with the scrollbar unaware
        of it. Asking the layout for `heightForWidth` at the real width is the
        supported way to reconcile the two.
        """
        super().resizeEvent(event)
        self._fit_body_height()

    def _fit_body_height(self) -> None:
        body = self.widget()
        if body is None:
            return
        layout = body.layout()
        if layout is None or not layout.hasHeightForWidth():
            return
        needed = layout.heightForWidth(self.viewport().width())
        if needed > 0 and needed != body.minimumHeight():
            body.setMinimumHeight(needed)

    def _clear(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # setParent(None) first: deleteLater alone defers destruction, so
                # the old widget keeps painting over the new content until the
                # event loop gets around to it.
                widget.setParent(None)
                widget.deleteLater()
        self._body.setMinimumHeight(0)
        self.verticalScrollBar().setValue(0)

    def show_placeholder(self, text: str) -> None:
        self._clear()
        label = QLabel(text)
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet("color:#6a6a70; font-size:13px;")
        self._layout.addWidget(label)
        self._layout.addStretch(1)

    def show_mission_result(self, path: Path) -> None:
        self._clear()
        try:
            saved = read_saved_mission(path)
            overview = cruise_stability_overview(saved)
            flow5 = flow5_overview(saved)
        except (OSError, ValueError, EOFError):
            self.show_placeholder("The mission result could not be read.")
            return
        installation = saved_installation_view(saved)
        if not overview and not flow5 and installation is None:
            self.show_placeholder("This run has no cruise stability summary.")
            return
        if installation is not None:
            self._layout.addWidget(_section("Proposed propulsion installation"))
            self._layout.addWidget(installation)
        if overview:
            self._add_cruise_stability(saved, overview)
        if flow5:
            self._add_flow5(saved, flow5)
        self._layout.addStretch(1)
        QTimer.singleShot(0, self._fit_body_height)

    def _add_flow5(self, saved, overview) -> None:
        self._layout.addWidget(_section("flow5 induced-drag comparison"))

        def line(text):
            label = QLabel(text)
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            self._layout.addWidget(label)

        line(overview["note"])
        if method := overview.get("method"):
            line(method)
        for phase, row in overview["phases"].items():
            line(f"{phase.capitalize()} · {row['status']}")
            if selected := row["selected"]:
                value = _fmt(selected["value"], ".5g", f" {row['units']}")
                line(f"{selected['case_id']} · state {selected['state_id']} · {row['rule']} {value}")
            condition = row["condition"]
            if condition:
                cg = condition.get("cg_xyz_m")
                line(" · ".join(str(value) for value in (
                    condition.get("day"), condition.get("mass_case"), condition.get("placement"),
                    _fmt(condition["speed_m_s"], ".5g", " m/s") if "speed_m_s" in condition else None,
                    f"CG x {_fmt(cg[0], '.5g', ' m')}" if cg else None,
                    f"Climb target {_fmt(condition['climb_target_m_s'], '.5g', ' m/s')}"
                    if phase == "climb" and condition.get("climb_target_m_s") is not None else None,
                ) if value is not None))
            line(f"Coverage {row['coverage']} · {row['eligible_count']} of {row['considered_count']} cases supported")
            if len(row["ties"]) > 1:
                line(f"Tied cases · {', '.join(row['ties'])}")
            if row["coverage_gaps"]:
                line(f"Coverage gaps · {', '.join(row['coverage_gaps'])}")
            if values := row.get("discrepancies"):
                def show(key, units):
                    return _fmt(values.get(key), ".5g", units)

                line(f"Incidence · AVL {show('avl_alpha_deg', '°')} · flow5 {show('flow5_alpha_deg', '°')}"
                     f" · lift mismatch {show('lift_error_n', ' N')}")
                line(f"Induced drag · AVL {show('avl_induced_drag_n', ' N')}"
                     f" · flow5 {show('flow5_induced_drag_n', ' N')}"
                     f" · difference {show('induced_drag_delta_n', ' N')}")
                line(f"Axial residual · AVL {show('axial_residual_n', ' N')}"
                     f" · with flow5 induced drag {show('axial_residual_with_flow5_n', ' N')}"
                     f" · change {show('axial_residual_change_n', ' N')}")
                line(f"Pitch moment difference {show('pitch_difference_nm', ' N·m')}"
                     f" · hypothetical pitch residual {show('hypothetical_pitch_residual_nm', ' N·m')}")
                line(f"Maximum half-span cumulative lift difference {show('max_half_lift_difference_pp', ' pp')}"
                     f" at projected span station {show('projected_y_m', ' m')}")
            for warning in row["warnings"]:
                line(warning)
            links = " · ".join(
                f'<a href="{escape(pointer, quote=True)}">{escape(name)}</a>'
                for name, pointer in row["evidence_links"].items()
            )
            label = QLabel(links)
            label.setTextFormat(Qt.RichText)
            label.setWordWrap(True)
            label.linkActivated.connect(lambda pointer: self._show_saved_evidence(
                saved, pointer, read_flow5_evidence, "Saved flow5 evidence",
            ))
            self._layout.addWidget(label)

    def _add_cruise_stability(self, saved, overview) -> None:
        self._layout.addWidget(_section("Cruise stability model results"))
        titles = {"W6": "Directional stability and dihedral effect", "W12": "Lateral dynamics"}
        for requirement, summary in overview.items():
            title = QLabel(f"{requirement} · {titles[requirement]} · {summary['assessment']}")
            self._layout.addWidget(_fixed_height(title))
            for day, row in [("All days", summary), *summary["by_day"].items()]:
                counts = row["counts"]
                line = (
                    f"{day} · {counts['applicable']} applicable · {counts['pass']} pass · "
                    f"{counts['marginal']} marginal · {counts['fail']} fail · "
                    f"{counts['unresolved']} unresolved · {counts['conditional']} conditional"
                )
                label = QLabel(line)
                label.setWordWrap(True)
                self._layout.addWidget(label)
                governing = row["governing"]
                if governing is None:
                    continue
                band = governing["uncertainty_band"]
                band_text = f" · model band {band[0]:.5g} to {band[1]:.5g}" if band else ""
                method = f"{governing['method']}<br>" if governing.get("method") else ""
                details = (
                    f"{governing['case_id']} · {governing['day']} · {governing['mass_case']} mass "
                    f"{_fmt(governing['mass_kg'], '.4g', ' kg')} · "
                    f"{governing['placement']} · {governing['power_state']}<br>{method}"
                    f"{governing['quantity']} · {_fmt(governing['value'], '.5g')} "
                    f"{governing['units'] or ''} · limit {_fmt(governing['limit'], '.5g')} · "
                    f"margin {_fmt(governing['margin'], '+.5g')}{band_text}"
                )
                links = " · ".join(
                    f'<a href="{escape(pointer, quote=True)}">{escape(name)}</a>'
                    for name, pointer in governing["evidence_links"].items()
                )
                detail = QLabel(f"{escape(details).replace('&lt;br&gt;', '<br>')}<br>{links}")
                detail.setTextFormat(Qt.RichText)
                detail.setWordWrap(True)
                detail.linkActivated.connect(lambda pointer: self._show_stability_evidence(saved, pointer))
                self._layout.addWidget(detail)

    def _show_stability_evidence(self, saved, pointer) -> None:
        self._show_saved_evidence(saved, pointer, read_cruise_stability_evidence, "Saved cruise stability evidence")

    def _show_saved_evidence(self, saved, pointer, read_evidence, title) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        view = QTextEdit(dialog)
        view.setReadOnly(True)
        try:
            value = read_evidence(saved, pointer)
        except (KeyError, TypeError):
            view.setPlainText("This saved record does not contain the selected evidence.")
        else:
            view.setPlainText(json.dumps(value, indent=2))
        layout.addWidget(view)
        dialog.resize(720, 480)
        dialog.exec()

    def show_run(self, summary: RunSummary) -> None:
        self._clear()
        if summary.error:
            self.show_placeholder(f"{summary.stamp}\n\n{summary.error}")
            return

        title = QLabel(summary.aircraft or summary.stamp)
        title.setStyleSheet("font-size:17px; font-weight:600;")
        self._layout.addWidget(_fixed_height(title))

        subtitle = QLabel(
            f"{summary.mission} · {summary.created or summary.stamp}"
            f" · {'optimized' if summary.optimized else 'evaluation'}"
        )
        subtitle.setStyleSheet("color:#9a9aa0; font-size:12px;")
        self._layout.addWidget(_fixed_height(subtitle))

        headline = QLabel(summary.objective_text)
        headline.setFont(fonts.mono(22, bold=True))
        headline.setStyleSheet("color:#8ab4f8; margin-top:10px;")
        self._layout.addWidget(_fixed_height(headline))
        objective_label = QLabel(summary.objective)
        objective_label.setStyleSheet("color:#9a9aa0; font-size:11px;")
        self._layout.addWidget(_fixed_height(objective_label))

        data = {}
        try:
            data = runindex.load_full(summary.path)
        except (OSError, ValueError):
            pass
        # Every block goes through `runindex.mapping`, not `... or {}`. The
        # latter covers a block that is MISSING or null and nothing else, so one
        # that is present but is a list, a string or a number reached the next
        # `.get` and raised — inside a selection slot, on a run the user had just
        # clicked. Same guard `runindex.summarize` uses on the same file.
        performance = runindex.mapping(data.get("performance"))
        best = runindex.mapping(performance.get("best"))
        masses = runindex.mapping(data.get("masses"))
        geometry = runindex.mapping(data.get("geometry"))

        if (installation := saved_installation_view(data)) is not None:
            self._layout.addWidget(_section("Proposed propulsion installation"))
            self._layout.addWidget(installation)
        if overview := cruise_stability_overview(data):
            self._add_cruise_stability(data, overview)
        if flow5 := flow5_overview(data):
            self._add_flow5(data, flow5)
        self._layout.addWidget(_section("flight point"))
        grid = MetricGrid()
        grid.add("cruise speed", _fmt(summary.v_ms, ".2f", " m/s"))
        grid.add("L/D", _fmt(best.get("L_over_D"), ".2f"), column=1)
        grid.add("bus power", _fmt(best.get("P_elec_w"), ".1f", " W"))
        grid.add("CL", _fmt(best.get("CL"), ".3f"), column=1)
        grid.add("alpha", _fmt(best.get("alpha_deg"), ".2f", "°"))
        grid.add("rpm", _fmt(best.get("rpm"), ".0f"), column=1)
        self._layout.addWidget(grid)

        self._layout.addWidget(_section("geometry & mass"))
        grid = MetricGrid()
        grid.add("span", _fmt(geometry.get("span_m"), ".3f", " m"))
        grid.add("projected span", _fmt(geometry.get("span_projected_m"), ".3f", " m"), column=1)
        grid.add("wing area", _fmt(geometry.get("area_m2"), ".4f", " m²"))
        grid.add("aspect ratio", _fmt(geometry.get("aspect_ratio"), ".2f"), column=1)
        grid.add("AUW", _fmt(masses.get("auw_kg"), ".3f", " kg"))
        grid.add("wing loading", _fmt(masses.get("wing_loading_g_dm2"), ".1f", " g/dm²"), column=1)
        grid.add("CG", _fmt(masses.get("x_cg_m"), ".4f", " m"))
        self._layout.addWidget(grid)

        # Equipment manifest (MODEL_DETAILS 10) — only for aircraft that carry
        # one; the block is simply absent otherwise. What is worth a whole
        # section here is the pair of numbers a lumped mass model could never
        # show: which mass basis the run was solved on, and what the OTHER basis
        # does to the balance. "142 minutes" means two different things
        # depending on whether the parts were the example ones or the heaviest
        # legal substitutes.
        eq = runindex.mapping(masses.get("equipment"))
        if eq and not eq.get("failed"):
            self._layout.addWidget(_section("equipment"))
            grid = MetricGrid()
            totals_est = runindex.mapping(eq.get("totals_est"))
            est = totals_est.get("total_kg")
            mx = runindex.mapping(eq.get("totals_max")).get("total_kg")
            grid.add("airborne parts", str(totals_est.get("n_items", "—")))
            grid.add("fit / mass basis",
                     f"{eq.get('fit', '—')} / {eq.get('basis_solved', '—')}", column=1)
            grid.add("est / max mass",
                     "—" if est is None or mx is None
                     else f"{est * 1000:.0f} / {mx * 1000:.0f} g")
            closure = runindex.mapping(eq.get("closure"))
            shift = runindex.mapping(closure.get("delta")).get("x_cg_m")
            grid.add("CG shift, est → max",
                     "—" if shift is None else f"{shift * 1000:+.1f} mm", column=1)
            self._layout.addWidget(grid)

            tail = runindex.mapping(eq.get("tail_group"))
            chips = ChipRow(top_margin=6)
            if tail.get("total_kg") is not None:
                over = (tail.get("over_by_kg") or 0) > 0
                # ADVISORY, not violated. The budget is reported and not
                # enforced (the printed-surface mass constants are
                # uncalibrated), so a red chip beside genuinely violated
                # constraints would claim the run broke a rule it never had.
                chips.add(Chip(
                    f"tail group {tail['total_kg'] * 1000:.0f} g "
                    f"of {tail['budget_kg'] * 1000:.0f} g"
                    + (" — over, advisory" if over else ""),
                    "advisory" if over else "neutral",
                ))
            self._layout.addWidget(chips)

        if summary.active_constraints or summary.violated_constraints:
            self._layout.addWidget(_section("constraints"))
            chips = ChipRow()
            for name in summary.active_constraints:
                chips.add(Chip(f"{name} binding", "active"))
            for name in summary.violated_constraints:
                chips.add(Chip(f"{name} violated", "violated"))
            self._layout.addWidget(chips)

        optimization = runindex.mapping(performance.get("optimization"))
        if optimization:
            self._layout.addWidget(_section("optimization"))
            grid = MetricGrid()
            grid.add("multistart spread", _fmt(optimization.get("multistart_objective_spread"), ".2e"))
            grid.add("NLP vs re-eval", _fmt(optimization.get("nlp_vs_reeval_gap"), ".2e"), column=1)
            shadow = optimization.get("shadow_price_obj_per_gram")
            grid.add("shadow price", _fmt(shadow, ".4f", " /g"))
            self._layout.addWidget(grid)

            studies = runindex.mapping(optimization.get("discrete_studies"))
            priced = runindex.mapping(optimization.get("priced_options"))
            if studies or priced:
                chips = ChipRow(top_margin=6)
                for attr, study in studies.items():
                    chips.add(
                        Chip(f"{attr}: {runindex.mapping(study).get('adopted')}", "neutral")
                    )
                # A PRICED option was measured and deliberately not adopted, so
                # its chip carries the price rather than a winner — otherwise it
                # would look like a study that chose the baseline.
                for attr, study in priced.items():
                    alternatives = runindex.mapping(runindex.mapping(study).get("alternatives"))
                    for cand, entry in alternatives.items():
                        delta = runindex.mapping(entry).get("delta_objective")
                        chips.add(Chip(
                            f"{attr}={cand} priced"
                            + ("" if delta is None else f" {delta:+.2f}"),
                            "advisory",
                        ))
                self._layout.addWidget(chips)

        self._layout.addWidget(_section("artifacts"))
        buttons = QWidget()
        row = QHBoxLayout(buttons)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for text, target, enabled in (
            ("Open report", summary.path / "report.html", summary.has_report),
            ("Open 3D model", summary.path / "interactive_3d.html", summary.has_3d),
            ("Open folder", summary.path, True),
        ):
            button = QPushButton(text)
            button.setEnabled(enabled)
            button.clicked.connect(lambda _=False, p=target: _open(p))
            row.addWidget(button)
        row.addStretch(1)
        self._layout.addWidget(_fixed_height(buttons))

        # A LIST, or nothing. A bare string is iterable, so `notes: "one note"`
        # rendered thirty-three bullets, one per character — the run.json schema
        # says list, but this pane also reads artifacts written by other versions.
        notes = data.get("notes")
        notes = notes if isinstance(notes, list) else ([notes] if notes else [])
        if notes:
            self._layout.addWidget(_section("notes"))
            for note in notes:
                label = QLabel(f"• {note}")
                label.setWordWrap(True)
                label.setStyleSheet("color:#9a9aa0; font-size:11px;")
                self._layout.addWidget(label)

        self._layout.addStretch(1)
        QTimer.singleShot(0, self._fit_body_height)


def _open(path: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


# Rows of the comparison table: (label, extractor). Keeping this a plain list
# makes "compare on X too" a one-line change.
_COMPARE_ROWS: list[tuple[str, callable]] = [
    ("objective", lambda s, d: s.objective_text),
    ("cruise speed [m/s]", lambda s, d: _fmt(s.v_ms, ".2f")),
    ("L/D", lambda s, d: _fmt(((d.get("performance") or {}).get("best") or {}).get("L_over_D"), ".2f")),
    ("bus power [W]", lambda s, d: _fmt(((d.get("performance") or {}).get("best") or {}).get("P_elec_w"), ".1f")),
    ("span [m]", lambda s, d: _fmt((d.get("geometry") or {}).get("span_m"), ".3f")),
    ("projected span [m]", lambda s, d: _fmt((d.get("geometry") or {}).get("span_projected_m"), ".3f")),
    ("wing area [m²]", lambda s, d: _fmt((d.get("geometry") or {}).get("area_m2"), ".4f")),
    ("aspect ratio", lambda s, d: _fmt((d.get("geometry") or {}).get("aspect_ratio"), ".2f")),
    ("AUW [kg]", lambda s, d: _fmt((d.get("masses") or {}).get("auw_kg"), ".3f")),
    ("wing loading [g/dm²]", lambda s, d: _fmt((d.get("masses") or {}).get("wing_loading_g_dm2"), ".1f")),
    ("CG [m]", lambda s, d: _fmt((d.get("masses") or {}).get("x_cg_m"), ".4f")),
    ("static margin", lambda s, d: _fmt((d.get("constraints") or {}).get("static_margin"), ".4f")),
    ("stall [m/s]", lambda s, d: _fmt((d.get("constraints") or {}).get("v_stall_ms"), ".2f")),
    ("binding", lambda s, d: ", ".join(s.active_constraints) or "—"),
    ("violated", lambda s, d: ", ".join(s.violated_constraints) or "—"),
]


class CompareView(QWidget):
    """Selected runs as columns; differing values highlighted."""

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 20)
        title = QLabel("Compare")
        title.setStyleSheet("font-size:17px; font-weight:600;")
        layout.addWidget(title)
        self._hint = QLabel("Values that differ across the selected runs are highlighted.")
        self._hint.setStyleSheet("color:#9a9aa0; font-size:11px;")
        layout.addWidget(self._hint)
        self._table = QTableWidget()
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self._table, 1)

    def show_runs(self, summaries: list[RunSummary]) -> None:
        loaded = []
        for summary in summaries:
            try:
                loaded.append((summary, runindex.load_full(summary.path)))
            except (OSError, ValueError):
                loaded.append((summary, {}))

        self._table.clear()
        self._table.setColumnCount(len(loaded) + 1)
        self._table.setRowCount(len(_COMPARE_ROWS))
        self._table.setHorizontalHeaderLabels(
            ["", *[f"{s.stamp}\n{s.aircraft}" for s, _ in loaded]]
        )

        # Every cell gets an explicit colour: relying on the default palette over
        # alternating row backgrounds leaves the unchanged rows nearly invisible.
        same, differs, label_same, label_differs = (
            QColor("#8b8b92"),
            QColor("#8ab4f8"),
            QColor("#7a7a80"),
            QColor("#d4d4d8"),
        )
        for row, (label, extract) in enumerate(_COMPARE_ROWS):
            name = QTableWidgetItem(label)
            self._table.setItem(row, 0, name)
            values = []
            for column, (summary, data) in enumerate(loaded, start=1):
                try:
                    text = extract(summary, data)
                except Exception:  # noqa: BLE001 — a partial run must not break compare
                    text = "—"
                values.append(text)
                item = QTableWidgetItem(text)
                item.setFont(fonts.mono())
                self._table.setItem(row, column, item)

            row_differs = len(set(values)) > 1  # the point of the view: what changed
            name.setForeground(label_differs if row_differs else label_same)
            for column in range(1, len(loaded) + 1):
                self._table.item(row, column).setForeground(differs if row_differs else same)

        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for column in range(1, len(loaded) + 1):
            header.setSectionResizeMode(column, QHeaderView.Stretch)
        self._table.resizeRowsToContents()
