"""PySide6 desktop application: chromatograms, spectra, species tables, integration events."""

from __future__ import annotations

import copy
import sys
import traceback
import warnings
from html import escape
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStatusBar,
    QTableView,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..aliases import ENV_VAR, AliasError, Aliases, AliasWarning
from ..core.method import IntegrationEvent, Method, bundled_methods
from ..core.model import Run
from ..core.polarity import PolarityError
from ..process import (
    ProcessResult,
    process_run,
    reintegrate,
    set_primary_basis,
    set_split_view,
)
from .models import DictTableModel, EventTableModel

pg.setConfigOptions(antialias=True)


def _message(parent, icon, title: str, text: str) -> None:
    """A message box showing ``text`` as plain text: an error can quote a file, trace or method
    name holding '<' or '&', which Qt would otherwise take for markup."""
    box = QMessageBox(icon, title, text, QMessageBox.StandardButton.Ok, parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.exec()


def alias_dialog(text: str, fatal: bool = False) -> None:
    """Show a note about the name aliases (an alias file holding no pair), or with ``fatal`` an
    error that keeps the application from starting (alias pairs that cannot be used), in a
    dialog: the application may run without a console (a shortcut to pythonw), where nothing
    printed is seen."""
    QApplication.instance() or QApplication(sys.argv)
    if fatal:
        _message(None, QMessageBox.Icon.Critical, "lcmsdeconv: name aliases",
                 f"{text}\n\nThe application was not started: correct the alias pairs (--alias, "
                 f"--alias-file, or the {ENV_VAR} environment variable and the file it names) "
                 "and start it again.")
    else:
        _message(None, QMessageBox.Icon.Warning, "lcmsdeconv: name aliases", text)


def _apply_theme(app) -> None:
    """Match plot colours to the desktop palette (chromatography software is usually light)."""
    palette = app.palette()
    dark = palette.window().color().lightness() < 128
    pg.setConfigOption("background", "#16181a" if dark else "#ffffff")
    pg.setConfigOption("foreground", "#e8e8e8" if dark else "#1a1a1a")


class ProcessWorker(QObject):
    """Runs processing off the UI thread."""

    finished = Signal(object)
    failed = Signal(str)
    #: a PolarityError: scans without a polarity tag and none stated for them, a statement the
    #: run's tags contradict, or no scans of the method's polarity (shown as a message with its
    #: remedies, not a traceback)
    refused = Signal(object)
    progress = Signal(str)

    def __init__(self, run: Run, method: Method, model_path: str | None = None,
                 assume_polarity: str | None = None):
        super().__init__()
        self.run = run
        self.method = method
        self.model_path = model_path
        self.assume_polarity = assume_polarity

    def run_processing(self):
        try:
            result = process_run(self.run, self.method, model_path=self.model_path,
                                 progress=lambda m: self.progress.emit(m),
                                 assume_polarity=self.assume_polarity)
            self.finished.emit(result)
        except PolarityError as exc:
            self.refused.emit(exc)
        except Exception:
            self.failed.emit(traceback.format_exc())


def species_columns(rows: list[dict], merged: bool = False) -> list[tuple[str, str]]:
    """The species table's columns: the primary mass, the monoisotopic mass (an empty cell shows
    a dash, its tooltip the reason) and, where some row's primary is monoisotopic, the average
    mass; under an average primary the first mass column says it is the average mass. The areas
    of the base form, of all forms and merged (the area the all-forms percent is computed from),
    then both percents, the primary one (``merged``: all forms; else the base form) first and so
    marked."""
    mono = any(r.get("mass_type") == "mono" for r in rows)
    masses = ([("mass", "Mass (Da)"), ("mass_mono", "Monoisotopic (Da)"),
               ("mass_average", "Average (Da)")] if mono
              else [("mass", "Average mass (Da)"), ("mass_mono", "Monoisotopic (Da)")])
    pcts = [("percent_base", "% (base form, primary)"), ("percent_merged", "% (all forms)")]
    if merged:
        pcts = [("percent_merged", "% (all forms, primary)"), ("percent_base", "% (base form)")]
    # where the run split a species from an adduct form, the form and its parent, by row
    isobaric = [("isobaric_with_text", "Isobaric with")] if any(
        "isobaric_with" in r for r in rows) else []
    return ([("name", "Species")] + masses
            + [("delta_vs_main", "\u0394 vs main"), ("rt", "RT (min)"), ("area", "Area (base form)"),
               ("area_all_forms", "Area (all forms)"), ("area_merged", "Area (merged)")] + pcts
            + [("charges", "Charges"), ("mass_spread_ppm", "Spread (ppm)"),
               ("adducts", "Adducts")] + isobaric + [("annotation", "Annotation")])


#: the peak table's columns
PEAK_COLUMNS = [("id", "#"), ("rt", "RT (min)"), ("start", "Start"), ("end", "End"),
                ("area", "Area"), ("height", "Height"), ("width_half", "Width 50%"),
                ("area_pct", "Area %"), ("tailing", "Tailing"), ("code", "Code")]


def purity_peak_rows(result, table, reading: str) -> list[dict]:
    """The rows of the purity signal's peak table where the method scopes the UV purity: each
    peak's own values with its area % in ``reading`` (all, sample or ms; None where that reading
    does not count it), whether that reading counts it and why not, and its notes (shoulder,
    the scope's flag, the piece of the same species it belongs with). Read from the result: no
    processing."""
    from ..quant.purity import reading_percents

    pcts = reading_percents(result.purity or {}).get(reading, {})
    per = (getattr(result, "uv_scope", None) or {}).get("peaks", {})
    rows = []
    for p in table.peaks:
        d = p.to_dict()
        e = per.get(p.id)
        d["reading_pct"] = pcts.get(p.id)
        d["counted"] = ("-" if e is None else "yes" if reading in e["counted_in"]
                        else f"no: {e['reasons'][reading]}")
        notes = [f for f in p.flags if f != "solvent"]
        if e is not None and e.get("flag"):
            notes.append(e["flag"])
        if e is not None and e.get("same_species_as") is not None:
            notes.append(f"same species as #{e['same_species_as']}")
        d["note"] = "; ".join(notes)
        rows.append(d)
    return rows


def species_rows(result, merged: bool | None = None) -> list[dict]:
    """The species table's rows: the impurity table's, each followed, where the adduct forms are
    listed unmerged, by its forms reported apart (folded or listed apart) as indented rows ("+Na
    form of 6,000.00", its amount and its share of the species' all forms)."""
    from ..chem.adducts import adduct_label_text

    merged = bool(getattr(result, "adduct_forms_merged", False)) if merged is None else merged
    masses = {s.id: s.mass for s in getattr(result, "species", ())}
    rows = []
    for r in result.impurities:
        iw = r.get("isobaric_with")
        if isinstance(iw, dict):  # a species split from an adduct form: the form and its parent
            r = dict(r, isobaric_with_text=f"{adduct_label_text(iw.get('adduct_form') or '')} "
                                           f"form of {masses.get(iw.get('species'), 0.0):,.2f}")
        rows.append(r)
    forms = getattr(result, "adduct_forms", None) or []
    if merged or not forms:
        return rows
    by_parent: dict = {}
    for f in forms:
        if f.get("how") in ("folded", "marked"):
            by_parent.setdefault(f.get("parent"), []).append(f)
    out = []
    for r in rows:
        out.append(r)
        for f in sorted(by_parent.get(r.get("id"), []), key=lambda x: -(x.get("amount") or 0)):
            note = f"{100.0 * (f.get('share_of_parent') or 0.0):.1f} % of its all forms"
            if f.get("kept_out"):
                note += f"; {f['kept_out']}"
            if f.get("read_off"):
                note += f"; read one isotope off ({f['read_off']})"
            out.append({"id": f.get("id") if f.get("how") == "marked" else None,
                        "name": f"    {adduct_label_text(f.get('adduct') or '')} form of "
                                f"{r.get('mass', 0.0):,.2f}",
                        "mass": f.get("mass"), "mass_mono": f.get("mass_mono"),
                        "rt": f.get("rt_apex"), "area_all_forms": f.get("amount"),
                        "area_merged": 0.0 if f.get("kept_out") else f.get("amount"),
                        "percent_merged": f.get("percent_merged"), "annotation": note,
                        "form_row": True})
    return out


class MainWindow(QMainWindow):
    """The application's window. ``aliases`` (:class:`lcmsdeconv.aliases.Aliases`; default: the
    pairs of the file LCMSDECONV_ALIAS_FILE names) are applied to every run and method as it is
    read or loaded, and to the paths and error texts the window shows, so that its tables,
    legends, dialogs and the reports it exports show NEW in place of OLD; the status bar shows
    the number of pairs in effect. The method's trace references are resolved against the run as
    read when it is processed (:meth:`_method_for_run`)."""

    def __init__(self, run_file: str | None = None, method_name: str | None = None,
                 waters_function: int | None = None, aliases: Aliases | None = None):
        super().__init__()
        self.setWindowTitle("lcmsdeconv")
        self.resize(1280, 860)
        self.aliases = Aliases.from_env() if aliases is None else aliases
        self.run: Run | None = None
        self._run_read: Run | None = None  # the run as read, before aliasing
        self.result: ProcessResult | None = None
        refused = None
        try:
            self._method_read: Method = (Method.load(method_name) if method_name
                                         else Method.load("rplc_pos_protein"))
        except ValueError as exc:  # a setting refused (assume_polarity, rt_window, lock_mass_mz)
            refused = f"method {method_name}: {exc} (rplc_pos_protein is loaded instead)"
            self._method_read = Method.load("rplc_pos_protein")
        self.method: Method = self.aliases.alias_method(self._method_read)
        self._thread: QThread | None = None
        self._worker: ProcessWorker | None = None
        self._run_status = ""  # the status bar's text on the run loaded, its untagged scans aside

        self._build_ui()
        if refused:
            _message(self, QMessageBox.Icon.Warning, "Method", self.aliases.apply(refused))
        if run_file:
            self.load_run(run_file, function=waters_function)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(8, 8, 8, 8)

        bar = QHBoxLayout()
        self.open_btn = QPushButton("Open run…")
        self.open_btn.clicked.connect(self.on_open)
        self.method_box = QComboBox()
        self.method_box.addItems(bundled_methods())
        idx = self.method_box.findText(self.method.name)
        if idx >= 0:
            self.method_box.setCurrentIndex(idx)
        self.method_box.currentTextChanged.connect(self.on_method_changed)
        self.process_btn = QPushButton("Process")
        self.process_btn.clicked.connect(self.on_process)
        self.process_btn.setEnabled(False)
        self.report_btn = QPushButton("Export report…")
        self.report_btn.clicked.connect(self.on_export_report)
        self.report_btn.setEnabled(False)
        # the polarity of the run's scans without a polarity tag: shown only for a run that has
        # such scans; "as the method says" passes none (the method's acquisition.assume_polarity)
        self.polarity_label = QLabel("Untagged scans:")
        self.polarity_box = QComboBox()
        for text, value in (("as the method says", None), ("positive", "positive"),
                            ("negative", "negative"), ("from the switching cycle", "cycle")):
            self.polarity_box.addItem(text, value)
        self.polarity_box.setToolTip(
            "The polarity of this run's scans that carry no polarity tag (some converters leave "
            "it out): the run is processed only once it is stated, here or by the method's "
            "acquisition.assume_polarity ('as the method says'). 'From the switching cycle' "
            "gives each the polarity of its position where the tagged scans switch polarity in "
            "a fixed cycle. Scans the file tags keep their polarity.")
        self.polarity_box.currentIndexChanged.connect(self._show_untagged)
        bar.addWidget(self.open_btn)
        bar.addWidget(QLabel("Method:"))
        bar.addWidget(self.method_box)
        bar.addWidget(self.polarity_label)
        bar.addWidget(self.polarity_box)
        self.polarity_label.setVisible(False)
        self.polarity_box.setVisible(False)
        bar.addWidget(self.process_btn)
        bar.addWidget(self.report_btn)
        bar.addStretch(1)
        outer.addLayout(bar)

        splitter = QSplitter(Qt.Vertical)
        # chromatogram + spectrum
        top = QSplitter(Qt.Horizontal)
        self.chrom_plot = pg.PlotWidget(title="Chromatogram")
        self.chrom_plot.setLabel("bottom", "Retention time", units="min")
        self.chrom_plot.addLegend(offset=(-10, 10))
        self.rt_line = pg.InfiniteLine(angle=90, movable=True, pen=pg.mkPen("#b45309", width=1))
        self.rt_line.sigPositionChanged.connect(self.on_rt_moved)
        self.chrom_plot.addItem(self.rt_line)
        self.region = pg.LinearRegionItem(brush=pg.mkBrush(27, 110, 194, 40))
        self.region.setZValue(-10)
        self.chrom_plot.addItem(self.region)
        top.addWidget(self.chrom_plot)

        right = QSplitter(Qt.Vertical)
        self.spectrum_plot = pg.PlotWidget(title="Raw spectrum")
        self.spectrum_plot.setLabel("bottom", "m/z")
        self.mass_plot = pg.PlotWidget(title="Deconvolved mass spectrum")
        self.mass_plot.setLabel("bottom", "Neutral mass", units="Da")
        right.addWidget(self.spectrum_plot)
        right.addWidget(self.mass_plot)
        top.addWidget(right)
        top.setSizes([700, 560])
        splitter.addWidget(top)

        tabs = QTabWidget()
        species_tab = QWidget()
        sl = QVBoxLayout(species_tab)
        sl.setContentsMargins(0, 0, 0, 0)
        # the primary amount basis: base forms (the forms listed beside their parents) or all
        # forms (merged into them); both are always in the table and the outputs
        self.merge_box = QCheckBox("Merge adduct forms into their parents")
        self.merge_box.setChecked(bool(self.method.quant.merge_adduct_forms))
        self.merge_box.setToolTip(
            "Unticked: the adduct forms identified are listed beside their parents and each "
            "species' primary % is its base form's. Ticked: they are counted into their parents "
            "and the primary % is the all-forms share (forms left out as contested or ambiguous "
            "excepted). Both percents are always shown; the report exported follows this box. "
            "The method's quant.merge_adduct_forms sets it.")
        self.merge_box.toggled.connect(self.on_merge_toggled)
        sl.addWidget(self.merge_box)
        # species split from an adduct form by their elution profile, shown as species (the
        # processing's reading) or as part of their parent's form
        self.split_box = QCheckBox("Show split species as part of their parent's form")
        self.split_box.setChecked(False)
        self.split_box.setEnabled(False)
        self.split_box.setToolTip(
            "Species isobaric with an adduct form of a co-eluting species are split from it by "
            "their elution profile (linking.split_isobaric_forms; the 'Isobaric with' column "
            "names the form). Ticked: they are shown as part of that form again, as without the "
            "split (nothing is reprocessed); the report exported follows this box. --no-isobaric-"
            "split turns the split off when processing from the command line.")
        self.split_box.toggled.connect(self.on_split_view_toggled)
        sl.addWidget(self.split_box)
        self.species_model = DictTableModel(
            species_columns([]),
            formats={"mass": ",.2f", "mass_mono": ",.4f", "mass_average": ",.2f",
                     "delta_vs_main": "+.3f", "rt": ".3f", "area": ",.0f",
                     "area_all_forms": ",.0f", "area_merged": ",.0f", "percent": ".4f",
                     "percent_base": ".4f", "percent_merged": ".4f", "mass_spread_ppm": ".1f"},
            tooltips={"mass_mono": "mass_mono_reason"}, empty={"mass_mono": "\u2014"})
        self.species_view = QTableView()
        self.species_view.setModel(self.species_model)
        self.species_view.setSelectionBehavior(QTableView.SelectRows)
        self.species_view.clicked.connect(self.on_species_clicked)
        sl.addWidget(self.species_view)
        tabs.addTab(species_tab, "Species and impurities")

        self.peaks_model = DictTableModel(
            PEAK_COLUMNS,
            formats={"rt": ".3f", "start": ".3f", "end": ".3f", "area": ",.1f",
                     "height": ",.1f", "width_half": ".4f", "area_pct": ".3f", "tailing": ".2f",
                     "reading_pct": ".3f"}, empty={"reading_pct": "\u2014"})
        peak_tab = QWidget()
        pl = QVBoxLayout(peak_tab)
        signal_row = QHBoxLayout()
        self.signal_box = QComboBox()
        self.signal_box.currentTextChanged.connect(self.on_signal_changed)
        signal_row.addWidget(self.signal_box, 1)
        # the UV purity's reading shown (where the method scopes it): read from the result
        from ..report.html import READING_NAMES

        self.reading_box = QComboBox()
        for key, text in READING_NAMES.items():
            self.reading_box.addItem(f"purity reading: {text}", key)
        self.reading_box.setToolTip(
            "Which UV peaks count in the purity: all peaks (but a solvent event's); sample (but "
            "those shown not to be the sample's); ms (only those carrying its species). The "
            "method's quant.uv_purity_scope sets the primary reading, which the report and "
            "results.json put first; another is shown here without processing again.")
        # a bound method, not a lambda holding the window: the window is freed with its widgets
        self.reading_box.currentIndexChanged.connect(self.on_reading_changed)
        self.reading_box.setVisible(False)
        signal_row.addWidget(self.reading_box)
        pl.addLayout(signal_row)
        self.peaks_view = QTableView()
        self.peaks_view.setModel(self.peaks_model)
        self.peaks_view.setSelectionBehavior(QTableView.SelectRows)
        pl.addWidget(self.peaks_view)
        tabs.addTab(peak_tab, "Peaks")

        tabs.addTab(self._build_events_tab(), "Integration events")
        self.warn_text = QTextEdit()
        self.warn_text.setReadOnly(True)
        tabs.addTab(self.warn_text, "Warnings")
        splitter.addWidget(tabs)
        splitter.setSizes([520, 320])
        outer.addWidget(splitter)

        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Open an mzML run to begin")
        self.alias_label: QLabel | None = None
        if self.aliases:  # so the pairs can be seen to be in effect
            n = len(self.aliases)
            self.alias_label = QLabel(f"name aliases: {n} {'pair' if n == 1 else 'pairs'}")
            self.statusBar().addPermanentWidget(self.alias_label)

    def _build_events_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        form = QFormLayout()
        self.slope_spin = QDoubleSpinBox()
        self.slope_spin.setRange(0.0, 1e12)
        self.slope_spin.setDecimals(4)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(0.001, 60.0)
        self.width_spin.setDecimals(4)
        self.width_spin.setSingleStep(0.01)
        self.area_reject_spin = QDoubleSpinBox()
        self.area_reject_spin.setRange(0.0, 1e12)
        self.height_reject_spin = QDoubleSpinBox()
        self.height_reject_spin.setRange(0.0, 1e12)
        self.signal_events_box = QComboBox()
        self.signal_events_box.addItems(["tic", "uv", "deic"])
        self.signal_events_box.currentTextChanged.connect(self._load_integration_settings)
        form.addRow("Signal", self.signal_events_box)
        form.addRow("Slope sensitivity (0 = auto)", self.slope_spin)
        form.addRow("Peak width (min)", self.width_spin)
        form.addRow("Area reject", self.area_reject_spin)
        form.addRow("Height reject", self.height_reject_spin)
        lay.addLayout(form)

        self.events_model = EventTableModel()
        self.events_view = QTableView()
        self.events_view.setModel(self.events_model)
        lay.addWidget(self.events_view)

        row = QHBoxLayout()
        self.event_type = QComboBox()
        from ..chrom.events import ALL_EVENTS

        self.event_type.addItems(ALL_EVENTS)
        add = QPushButton("Add event")
        add.clicked.connect(self.on_add_event)
        rm = QPushButton("Remove selected")
        rm.clicked.connect(self.on_remove_event)
        reint = QPushButton("Re-integrate")
        reint.clicked.connect(self.on_reintegrate)
        row.addWidget(self.event_type)
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        row.addWidget(reint)
        lay.addLayout(row)
        self._load_integration_settings()
        return w

    # ------------------------------------------------------------------ actions
    def _load_integration_settings(self):
        s = self.method.integration_for(self.signal_events_box.currentText())
        self.slope_spin.setValue(float(s.slope_sensitivity))
        self.width_spin.setValue(float(s.peak_width))
        self.area_reject_spin.setValue(float(s.area_reject))
        self.height_reject_spin.setValue(float(s.height_reject))
        self.events_model.set_events(s.timed_events)

    def _save_integration_settings(self):
        s = self.method.integration_for(self.signal_events_box.currentText())
        s.slope_sensitivity = self.slope_spin.value()
        s.peak_width = self.width_spin.value()
        s.area_reject = self.area_reject_spin.value()
        s.height_reject = self.height_reject_spin.value()
        s.timed_events = self.events_model.events()

    def on_open(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open mzML or mzMLb", "",
            "mzML, mzMLb (*.mzML *.mzml *.mzMLb *.mzmlb);;All files (*)")
        if path:
            self.load_run(path)

    def load_run(self, path: str, function: int | None = None):
        """Read a run; ``function`` picks a Waters function (default: as read_mzml chooses). The
        run is kept aliased (``self.aliases``), and the path and errors are shown aliased."""
        from ..io.mzml import read_mzml

        shown = self.aliases.apply
        self.statusBar().showMessage(f"reading {shown(str(path))}…")
        QApplication.processEvents()
        try:
            run = read_mzml(path, function=function)
        except Exception as exc:
            _message(self, QMessageBox.Icon.Critical, "Could not read run", shown(str(exc)))
            return
        self._run_read, self.run = run, self.aliases.alias_run(run)
        self.process_btn.setEnabled(True)
        waters = (f", Waters function {self.run.meta['function']}"
                  if "waters_functions" in self.run.meta else "")
        untagged = self.run.polarity_tags()["untagged"]
        self.polarity_box.blockSignals(True)
        self.polarity_box.setCurrentIndex(0)
        self.polarity_box.blockSignals(False)
        self.polarity_label.setVisible(bool(untagged))
        self.polarity_box.setVisible(bool(untagged))
        # the polarities the file tags; scans without a tag are counted apart
        polarities = (sorted({s.polarity for s in self.run.spectra if s.polarity_tagged})
                      if untagged else self.run.polarities)
        self._run_status = (f"{shown(Path(path).name)}: {len(self.run.spectra)} frames{waters}, "
                            f"polarities {polarities}")
        self.statusBar().showMessage(self._run_status + self._untagged_status())
        # the note belongs to this run: a run whose scans are all tagged clears the last one's
        one = untagged == 1
        self.warn_text.setPlainText(
            f"{untagged} of this run's {len(self.run.spectra)} MS scans "
            f"{'carries' if one else 'carry'} no polarity tag. The run is processed only once "
            f"{'its' if one else 'their'} polarity is stated: choose it in 'Untagged scans' (or "
            "set the method's acquisition.assume_polarity); 'from the switching cycle' gives "
            "each the polarity of its position where the tagged scans switch polarity in a "
            "fixed cycle." if untagged else "")
        self._plot_raw_chromatograms()

    def _untagged_stated(self) -> str | None:
        """What is stated for the run's scans without a polarity tag when it is processed: the
        choice, else the method's acquisition.assume_polarity (positive, negative, cycle), else
        None (nothing: the run is then not processed)."""
        return self.polarity_box.currentData() or self.method.acquisition.assume_polarity

    def _untagged_read_as(self) -> str:
        """How the run's scans without a polarity tag are read, as text: "read as negative",
        "read from the switching cycle", "polarity not stated"."""
        stated = self._untagged_stated()
        return ("polarity not stated" if not stated else "read from the switching cycle"
                if stated == "cycle" else f"read as {stated}")

    def _untagged_status(self) -> str:
        """The status bar's note on the run's scans without a polarity tag ("" where it has
        none)."""
        untagged = self.run.polarity_tags()["untagged"] if self.run is not None else 0
        return (f"; {untagged} without a polarity tag ({self._untagged_read_as()})"
                if untagged else "")

    def _show_untagged(self, *_args):
        """The status bar and the raw spectrum's title again, where the run has scans without a
        polarity tag: the polarity they are read as follows the choice and the method."""
        if self.run is None or not self._untagged_status():
            return
        if self._run_status:
            self.statusBar().showMessage(self._run_status + self._untagged_status())
        self.on_rt_moved()

    def on_method_changed(self, name: str):
        try:
            method = Method.load(name)
        except Exception as exc:
            _message(self, QMessageBox.Icon.Warning, "Method", self.aliases.apply(str(exc)))
            return
        self._method_read, self.method = method, self.aliases.alias_method(method)
        self._load_integration_settings()
        self._show_untagged()
        self.merge_box.blockSignals(True)
        self.merge_box.setChecked(bool(self.method.quant.merge_adduct_forms))
        self.merge_box.blockSignals(False)

    def on_merge_toggled(self, checked: bool):
        """The primary amount basis flipped: the result's primary percents and its warnings
        follow (nothing is reprocessed), and so do the table and the report exported."""
        if self.result is None:
            return
        set_primary_basis(self.result, checked, "desktop application")
        self._show_species()
        self.warn_text.setPlainText("\n".join(self.result.warnings) or "No warnings.")

    def on_split_view_toggled(self, checked: bool):
        """Split species shown as species or as part of their parent's form: the result's
        tables follow (nothing is reprocessed), and so do the table and the report exported."""
        if self.result is None:
            return
        set_split_view(self.result, checked, "desktop application")
        self._show_species()

    def _show_species(self):
        """The species table for the result, on the basis the box chooses."""
        if self.result is None:
            return
        merged = bool(self.result.adduct_forms_merged)
        rows = species_rows(self.result, merged)
        self.species_model.set_columns(species_columns(self.result.impurities, merged))
        self.species_model.set_rows(rows)

    def _method_for_run(self) -> Method:
        """The method to process the run with: ``self.method`` (aliased, with the integration
        settings edited here), its trace references (``acquisition.uv_channel``,
        ``quant.purity_signal``; neither is edited here) naming the traces of the aliased run that
        the method as loaded named in the run as read
        (:meth:`lcmsdeconv.aliases.Aliases.alias_method` with the run). Without aliases,
        ``self.method``."""
        if not self.aliases or self._run_read is None:
            return self.method
        resolved = self.aliases.alias_method(self._method_read, self._run_read)
        method = copy.deepcopy(self.method)
        method.acquisition.uv_channel = resolved.acquisition.uv_channel
        method.quant.purity_signal = resolved.quant.purity_signal
        return method

    def on_process(self):
        if self.run is None:
            return
        self._save_integration_settings()
        self.process_btn.setEnabled(False)
        self.statusBar().showMessage("processing…")
        self._thread = QThread()
        self._worker = ProcessWorker(self.run, self._method_for_run(),
                                     assume_polarity=self.polarity_box.currentData())
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run_processing)
        self._worker.finished.connect(self.on_processed)
        self._worker.failed.connect(self.on_failed)
        self._worker.refused.connect(self.on_refused)
        self._worker.progress.connect(lambda m: self.statusBar().showMessage(m))
        self._thread.start()

    def _stop_worker(self):
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(2000)
            self._thread = None
            self._worker = None

    def on_processed(self, result):
        if self.aliases:  # processed aliased (the report's plots use more CJK fonts then)
            result.alias_pairs = len(self.aliases)
        self.result = result
        self._stop_worker()
        self.process_btn.setEnabled(True)
        self.report_btn.setEnabled(True)
        if bool(self.merge_box.isChecked()) != bool(result.adduct_forms_merged):
            # the box was flipped before processing: it chooses the primary basis
            set_primary_basis(result, self.merge_box.isChecked(), "desktop application")
        split = any(s.isobaric_with is not None for s in result.species)
        self.split_box.setEnabled(split)
        if split and self.split_box.isChecked():
            set_split_view(result, True, "desktop application")
        self._show_species()
        scope = (result.purity or {}).get("scope")
        if scope:  # the primary reading first
            self.reading_box.blockSignals(True)
            self.reading_box.setCurrentIndex(max(0, self.reading_box.findData(scope["primary"])))
            self.reading_box.blockSignals(False)
        self.signal_box.blockSignals(True)
        self.signal_box.clear()
        self.signal_box.addItems(list(result.peak_tables))
        self.signal_box.blockSignals(False)
        if result.peak_tables:
            self.on_signal_changed(next(iter(result.peak_tables)))
        self.warn_text.setPlainText("\n".join(result.warnings) or "No warnings.")
        self._plot_result()
        self.statusBar().showMessage(
            f"{len(result.species)} species in {result.timings.get('total_s', 0):.1f} s")

    def on_failed(self, message: str):
        self._stop_worker()
        self.process_btn.setEnabled(True)
        _message(self, QMessageBox.Icon.Critical, "Processing failed", self.aliases.apply(message))
        self.statusBar().showMessage("processing failed")

    def on_refused(self, exc: PolarityError):
        """The run's polarity is undetermined or does not fit the settings (PolarityError): its
        message, aliased, and for each statement for the run's untagged scans that lets the
        method process the run (``exc.remedies``), a button that makes it ("Read the untagged
        scans as negative", "... from the switching cycle") and processes the run again; for a
        Waters function that holds the method's polarity, a button that reads it."""
        self._stop_worker()
        self.process_btn.setEnabled(True)
        current = self.polarity_box.currentData()
        remedies = [r for r in getattr(exc, "remedies", ()) if r != current]
        source = self._run_read.source if self._run_read is not None else None
        function = exc.waters_function if source else None
        box = QMessageBox(QMessageBox.Icon.Warning, "Polarity", self.aliases.apply(str(exc)),
                          QMessageBox.StandardButton.Cancel if remedies or function
                          else QMessageBox.StandardButton.Ok, self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        retries = []  # (button, statement)
        for remedy in remedies:
            text = ("Read the untagged scans from the switching cycle" if remedy == "cycle"
                    else f"Read the untagged scans as {remedy}")
            retries.append((box.addButton(text, QMessageBox.ButtonRole.AcceptRole), remedy))
        switch = None
        if function is not None:
            switch = box.addButton(f"Read Waters function {function}",
                                   QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        self.statusBar().showMessage(
            "not processed: the run's polarity is undetermined or does not fit the method")
        clicked = box.clickedButton()
        chosen = next((r for b, r in retries if clicked is not None and clicked == b), None)
        if chosen is not None:
            self.polarity_box.setCurrentIndex(self.polarity_box.findData(chosen))
            self.polarity_label.setVisible(True)
            self.polarity_box.setVisible(True)
            self.on_process()
        elif switch is not None and clicked == switch:
            self.load_run(source, function=function)
            if self.run is not None and self.run.meta.get("function") == function:
                self.on_process()

    def on_reading_changed(self, _index: int) -> None:
        """Another UV purity reading chosen: the purity signal's table shows it (no processing)."""
        self.on_signal_changed(self.signal_box.currentText())

    def on_signal_changed(self, name: str):
        if not self.result or name not in self.result.peak_tables:
            return
        table = self.result.peak_tables[name]
        pur = self.result.purity or {}
        scoped = bool(pur.get("scope")) and name == pur.get("signal")
        self.reading_box.setVisible(scoped)
        if scoped:
            from ..report.html import READING_NAMES

            reading = self.reading_box.currentData() or pur["scope"]["primary"]
            self.peaks_model.set_columns(PEAK_COLUMNS + [
                ("reading_pct", f"% ({READING_NAMES[reading]})"), ("counted", "Counted"),
                ("note", "Note")])
            self.peaks_model.set_rows(purity_peak_rows(self.result, table, reading))
        else:
            self.peaks_model.set_columns(PEAK_COLUMNS)
            self.peaks_model.set_rows([p.to_dict() for p in table.peaks])

    def on_species_clicked(self, index):
        if not self.result:
            return
        row = self.species_model.row_dict(index.row())
        sid = row.get("id")
        sp = next((s for s in self.result.species if s.id == sid), None)
        if sp is None:
            return
        self.mass_plot.clear()
        self.mass_plot.plot(sp.time, sp.intensity, pen=pg.mkPen("#1b6ec2", width=2))
        self.mass_plot.setTitle(f"Deconvolved EIC {sp.mass:,.2f} Da")
        self.rt_line.setValue(sp.rt_apex)

    def on_rt_moved(self):
        if self.run is None:
            return
        rt = float(self.rt_line.value())
        frames = self.run.spectra
        if not frames:
            return
        i = int(np.argmin([abs(s.rt - rt) for s in frames]))
        s = frames[i]
        self.spectrum_plot.clear()
        self.spectrum_plot.plot(s.mz, s.intensity, pen=pg.mkPen("#1b6ec2", width=1))
        sign = (("+" if s.polarity > 0 else "-") if s.polarity_tagged
                else f"no polarity tag, {self._untagged_read_as()}")
        self.spectrum_plot.setTitle(f"Raw spectrum at {s.rt:.3f} min ({sign})")

    def on_add_event(self):
        t = float(self.rt_line.value()) if self.run else 0.0
        self.events_model.add_event(IntegrationEvent(t, self.event_type.currentText(), None))

    def on_remove_event(self):
        rows = self.events_view.selectionModel().selectedRows()
        for r in sorted((r.row() for r in rows), reverse=True):
            self.events_model.remove_row(r)

    def on_reintegrate(self):
        if not self.result:
            return
        self._save_integration_settings()
        name = self.signal_box.currentText()
        # within the analysis window the result was processed with; the purity follows the table
        table = reintegrate(self.result, name, self.method)
        if table is None:
            return
        self.on_signal_changed(name)
        self._plot_result()
        self.statusBar().showMessage(f"re-integrated {name}: {len(table)} peaks")

    def on_export_report(self):
        if not self.result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save report", "report.html", "HTML (*.html)")
        if not path:
            return
        from ..report.html import build_report

        # the result holds the aliased run and method: the report shows their aliased names
        build_report(self.result, path)
        self.statusBar().showMessage(f"report written to {self.aliases.apply(str(path))}")

    # ------------------------------------------------------------------ plots
    def _plot_raw_chromatograms(self):
        self.chrom_plot.clear()
        self.chrom_plot.addItem(self.rt_line)
        self.chrom_plot.addItem(self.region)
        if self.run is None:
            return
        tic = self.run.tic()
        self.chrom_plot.plot(tic.time, tic.intensity, pen=pg.mkPen("#1b6ec2", width=1),
                             name="TIC")
        for uv in self.run.uv_traces():
            # the legend shows names as HTML: escaped, '<' and '&' in a name show as written
            self.chrom_plot.plot(uv.time, uv.intensity, pen=pg.mkPen("#b45309", width=1),
                                 name=escape(uv.name, quote=False))
        if tic.time.size:
            self.rt_line.setValue(float(tic.time[int(np.argmax(tic.intensity))]))
            self.region.setRegion((float(tic.time.min()), float(tic.time.max())))
            self.on_rt_moved()

    def _plot_result(self):
        if not self.result:
            return
        self._plot_raw_chromatograms()
        for ch in self.result.chromatograms.values():
            # a UV trace with a blank subtracted: the trace integrated, its baselines drawn on it
            if ch.kind == "uv" and ch.meta.get("blank_subtracted"):
                self.chrom_plot.plot(ch.time, ch.intensity, pen=pg.mkPen("#15803d", width=1),
                                     name=escape(f"{ch.name} (blank subtracted)", quote=False))
        name = self.signal_box.currentText()
        table = self.result.peak_tables.get(name)
        ch = self.result.chromatograms.get(name)
        if table and ch is not None:
            for p in table.peaks:
                self.chrom_plot.plot([p.start, p.end], [p.baseline_start, p.baseline_end],
                                     pen=pg.mkPen("#c2410c", width=1, style=Qt.DashLine))
        self.mass_plot.clear()
        if self.result.species:
            masses = np.array([s.mass for s in self.result.species])
            inten = np.array([s.base_intensity for s in self.result.species])
            for m, i in zip(masses, inten):
                self.mass_plot.plot([m, m], [0, i], pen=pg.mkPen("#1b6ec2", width=2))
            self.mass_plot.setTitle("Deconvolved mass spectrum")


def launch(run_file: str | None = None, method: str | None = None,
           waters_function: int | None = None, aliases: Aliases | None = None) -> int:
    """Run the application; ``aliases`` as for :class:`MainWindow` (default: those of the
    file LCMSDECONV_ALIAS_FILE names, a problem with which is shown in a dialog: one that keeps
    them from being used returns 1 without opening the window), also applied to the warnings,
    log records and tracebacks printed while it runs, that of an error leaving it included
    (:meth:`lcmsdeconv.aliases.Aliases.console`)."""
    app = QApplication.instance() or QApplication(sys.argv)
    _apply_theme(app)
    if aliases is None:
        caught: list = []
        error = None
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", AliasWarning)
                aliases = Aliases.from_env()
        except AliasError as exc:
            error = str(exc)
        for w in caught:
            if issubclass(w.category, AliasWarning):
                if sys.stderr is not None:
                    print(f"WARNING: {w.message}", file=sys.stderr)
                alias_dialog(str(w.message))
            else:  # as it would have been shown
                warnings.showwarning(w.message, w.category, w.filename, w.lineno, w.file, w.line)
        if error is not None:
            if sys.stderr is not None:
                print(f"Error: {error}", file=sys.stderr)
            alias_dialog(error, fatal=True)
            return 1
    with aliases.console():
        win = MainWindow(run_file, method, waters_function=waters_function, aliases=aliases)
        win.show()
        return app.exec()
