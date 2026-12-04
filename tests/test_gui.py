"""Offscreen smoke tests for the desktop application (QT_QPA_PLATFORM=offscreen)."""

import os
import re

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from lcmsdeconv.core.method import IntegrationEvent  # noqa: E402
from lcmsdeconv.core.model import Chromatogram, Run, Spectrum  # noqa: E402


@pytest.fixture
def demo_run():
    rng = np.random.default_rng(0)
    spectra = []
    mz = np.linspace(500, 2000, 500)
    for i in range(20):
        prof = np.exp(-0.5 * ((np.arange(20) - 10) / 3) ** 2)[i]
        y = 1000 * prof * np.exp(-0.5 * ((mz - 1000) / 2) ** 2) + rng.random(500)
        spectra.append(Spectrum(mz, y, rt=0.1 * i, polarity=1, index=i, is_profile=True))
    t = np.linspace(0, 1.9, 40)
    uv = Chromatogram(t, np.exp(-0.5 * ((t - 1.0) / 0.3) ** 2) * 50, "UV1", "uv", "AU")
    return Run(spectra, {"UV1": uv}, name="demo")


def test_window_builds(qtbot):
    from lcmsdeconv.gui.app import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    assert win.method.name
    assert win.event_type.count() > 20
    # the primary (average) mass and the monoisotopic mass beside it; the merged amount beside the
    # two areas; both percents (base form, all forms)
    assert win.species_model.columnCount() == 14
    assert win.merge_box.text() == "Merge adduct forms into their parents"
    assert not win.merge_box.isChecked()  # the method's quant.merge_adduct_forms


def test_load_run_and_plot(qtbot, demo_run):
    from lcmsdeconv.gui.app import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    win.run = demo_run
    win._plot_raw_chromatograms()
    assert win.rt_line.value() > 0
    win.rt_line.setValue(1.0)
    win.on_rt_moved()
    assert "Raw spectrum" in win.spectrum_plot.plotItem.titleLabel.text


def test_names_show_as_written_in_the_legend_and_error_boxes(qtbot, demo_run, monkeypatch,
                                                            tmp_path):
    """pyqtgraph's legend and Qt's message boxes take text for markup: names holding '<' or '&'
    are escaped for the one and shown as plain text in the other."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox

    from lcmsdeconv.gui.app import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    names = ["UV <260> PRJ#1 & Co", "UV <b>x</b> \"q\""]
    t = np.linspace(0, 1.9, 40)
    win.run = Run(demo_run.spectra, {n: Chromatogram(t, np.ones(40), n, "uv") for n in names},
                  name="r")
    win._plot_raw_chromatograms()
    legend = win.chrom_plot.plotItem.legend
    assert [label.item.toPlainText() for _sample, label in legend.items] == ["TIC", *names]

    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box) or 0)
    win.load_run(str(tmp_path / "no <b>such</b> & run.mzML"))
    assert len(shown) == 1 and shown[0].textFormat() == Qt.TextFormat.PlainText
    assert "no <b>such</b> & run.mzML" in shown[0].text()


def test_event_table_edits(qtbot):
    from lcmsdeconv.gui.app import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    n0 = win.events_model.rowCount()
    win.event_type.setCurrentText("integration_off")
    win.on_add_event()
    assert win.events_model.rowCount() == n0 + 1
    idx = win.events_model.index(n0, 0)
    win.events_model.setData(idx, "3.5")
    assert abs(win.events_model.events()[n0].time - 3.5) < 1e-9
    win.events_model.remove_row(n0)
    assert win.events_model.rowCount() == n0


def test_save_and_load_integration_settings(qtbot):
    from lcmsdeconv.gui.app import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    win.width_spin.setValue(0.42)
    win.events_model.add_event(IntegrationEvent(1.0, "baseline_now", None))
    win._save_integration_settings()
    settings = win.method.integration_for("tic")
    assert abs(settings.peak_width - 0.42) < 1e-9
    assert any(e.event == "baseline_now" for e in settings.timed_events)
    win._load_integration_settings()
    assert abs(win.width_spin.value() - 0.42) < 1e-9


def test_table_models_format_values(qtbot):
    from lcmsdeconv.gui.models import DictTableModel

    m = DictTableModel([("mass", "Mass"), ("adducts", "Adducts")], formats={"mass": ",.2f"})
    m.set_rows([{"mass": 12345.678, "adducts": {"base": 0.9, "+Na": 0.1}}])
    from PySide6.QtCore import Qt

    assert m.data(m.index(0, 0), Qt.DisplayRole) == "12,345.68"
    assert "base 90.0%" in m.data(m.index(0, 1), Qt.DisplayRole)


def test_gui_displays_processed_result(qtbot):
    """The window must render a real ProcessResult: tables, plots and warnings."""
    import numpy as np

    from lcmsdeconv.core.method import Method
    from lcmsdeconv.gui.app import MainWindow
    from lcmsdeconv.process import process_run
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    cfg = SynthConfig(classes=[ClassConfig("peptide", (12000.0, 20000.0))], mode="rplc",
                      polarity=1, adduct_max_lambda=0.03)
    run, _ = generate_run(cfg, np.random.default_rng(5), n_peaks=1, rt_range=(0.5, 1.3),
                          scan_rate_hz=1.0)
    method = Method.load("rplc_pos_protein")
    method.deconvolution.max_components = 8
    result = process_run(run, method, model_path="comb")

    win = MainWindow()
    qtbot.addWidget(win)
    win.run = run
    win.on_processed(result)
    assert win.species_model.rowCount() > 0
    assert win.signal_box.count() > 0
    assert win.peaks_model.rowCount() >= 0
    assert win.report_btn.isEnabled()
    # selecting a species draws its deconvolved chromatogram
    win.on_species_clicked(win.species_model.index(0, 0))
    assert "Deconvolved EIC" in win.mass_plot.plotItem.titleLabel.text
    # an unscoped UV purity (every bundled method but the RDa one): no reading to choose
    assert not win.reading_box.isVisible()


def test_the_purity_reading_box_shows_each_reading_without_processing(qtbot):
    """Where the method scopes the UV purity, the purity signal's peak table shows each peak's
    area % in the reading chosen and whether it counts there, the primary reading first."""
    from lcmsdeconv.gui.app import MainWindow
    from lcmsdeconv.process import process_run
    from tests.test_uv_integration import _oligo_method, _oligo_run

    run, _, _ = _oligo_run()
    result = process_run(run, _oligo_method(), model_path="comb")
    win = MainWindow()
    qtbot.addWidget(win)
    win.run = run
    win.on_processed(result)
    win.signal_box.setCurrentText(result.purity["signal"])
    assert win.reading_box.currentData() == "sample"
    from PySide6.QtCore import Qt

    heads = [win.peaks_model.headerData(i, Qt.Horizontal) for i in
             range(win.peaks_model.columnCount())]
    assert heads[-3:] == ["% (sample)", "Counted", "Note"]
    counted = [win.peaks_model.row_dict(i)["counted"] for i in range(win.peaks_model.rowCount())]
    assert "yes" in counted and any(c.startswith("no: ") for c in counted)
    win.reading_box.setCurrentIndex(win.reading_box.findData("all"))
    counted = [win.peaks_model.row_dict(i)["counted"] for i in range(win.peaks_model.rowCount())]
    assert all(c == "yes" for c in counted)


def test_aliases_show_in_the_window_and_its_exports(qtbot, tmp_path, monkeypatch):
    """With alias pairs (here from $LCMSDECONV_ALIAS_FILE), the window shows NEW for OLD in its
    status bar, legend, tables and dialogs, the method it loads is aliased, it quantifies the
    trace the method names, and the report it exports holds no OLD (123456 and 654321 play
    project numbers, both aliased to one NEW)."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from lcmsdeconv.aliases import ENV_VAR, Aliases
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.gui.app import MainWindow
    from lcmsdeconv.io.mzml_writer import write_mzml
    from lcmsdeconv.process import process_run
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    cfg = SynthConfig(classes=[ClassConfig("peptide", (12000.0, 20000.0))], mode="rplc",
                      polarity=1, adduct_max_lambda=0.03)
    run, _ = generate_run(cfg, np.random.default_rng(5), n_peaks=1, rt_range=(0.5, 1.3),
                          scan_rate_hz=1.0)
    uv = run.chromatograms.pop("UV1")
    run.chromatograms["UV 123456"] = Chromatogram(uv.time, uv.intensity, "UV 123456", "uv", "mAU")
    run.chromatograms["UV 654321"] = Chromatogram(uv.time, 0.5 * uv.intensity, "UV 654321",
                                                  "uv", "mAU")
    path = write_mzml(run, tmp_path / "LC-123456-S.mzML")
    method = Method.load("rplc_pos_protein")
    method.name, method.description = "M-123456", "for project 123456"
    method.instrument.kind = "tof 123456"
    method.deconvolution.model, method.deconvolution.max_components = "comb", 8
    # the synthetic UV trace is one peak and no baseline (0.8 min): a slope threshold read from
    # its noise needs a baseline, so it is set by hand, as before 0.1.3
    method.integration["uv"].slope_sensitivity = 1.0
    method.acquisition.uv_channel = method.quant.purity_signal = "UV 654321"
    method.integration["tic"].timed_events = [IntegrationEvent(0.2, "note 123456", "by 123456")]
    method_file = tmp_path / "method-123456.yaml"
    method.to_yaml(method_file)
    pairs = tmp_path / "aliases.txt"
    pairs.write_text("123456=保密项目1\n654321=保密项目1\n", encoding="utf-8")
    monkeypatch.setenv(ENV_VAR, str(pairs))

    win = MainWindow(method_name=str(method_file))
    qtbot.addWidget(win)
    assert len(win.aliases) == 2 and win.method.name == "M-保密项目1"
    # the status bar shows that pairs are in effect (a window without any shows nothing)
    assert win.alias_label.text() == "name aliases: 2 pairs"
    assert win.alias_label.parent() is win.statusBar()
    plain = MainWindow(aliases=Aliases())
    qtbot.addWidget(plain)
    assert plain.alias_label is None
    events = win.events_model
    assert [events.data(events.index(0, c), Qt.DisplayRole) for c in (1, 2)] == [
        "note 保密项目1", "by 保密项目1"]
    win.load_run(str(path))
    assert win.statusBar().currentMessage().startswith("LC-保密项目1-S.mzML: ")
    legend = win.chrom_plot.plotItem.legend
    assert [label.item.toPlainText() for _sample, label in legend.items] == [
        "TIC", "UV 保密项目1", "UV 保密项目1 (2)"]

    # processed as the Process button processes: the method names the second trace still
    win.on_processed(process_run(win.run, win._method_for_run()))
    assert win.result.purity["signal"] == "UV 保密项目1 (2)"
    assert win.result.alias_pairs == 2  # its report's plots try more CJK fonts
    quantified = win.result.chromatograms["UV 保密项目1 (2)"]
    assert quantified.intensity is win._run_read.chromatograms["UV 654321"].intensity
    shown = [win.windowTitle(), win.statusBar().currentMessage(), win.warn_text.toPlainText()]
    shown += [win.signal_box.itemText(i) for i in range(win.signal_box.count())]
    for model in (win.species_model, win.peaks_model, win.events_model):
        shown += [str(model.data(model.index(r, c), Qt.DisplayRole))
                  for r in range(model.rowCount()) for c in range(model.columnCount())]
    assert "UV 保密项目1 (2)" in shown and not [s for s in shown if "123456" in s]

    out = tmp_path / "report-123456.html"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kw: (str(out), ""))
    win.on_export_report()
    assert win.statusBar().currentMessage() == (
        "report written to " + str(out).replace("123456", "保密项目1"))
    page = re.sub(r"data:image/png;base64,[A-Za-z0-9+/=]*", "", out.read_text(encoding="utf-8"))
    for text in ("LC-保密项目1-S", "M-保密项目1", "for project 保密项目1", "TOF 保密项目1",
                 "UV 保密项目1 (2)"):
        assert text in page, text
    assert "123456" not in page and "654321" not in page

    boxes = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: boxes.append(box) or 0)
    win.load_run(str(tmp_path / "missing-123456.mzML"))
    win.on_method_changed(str(tmp_path / "gone-123456.yaml"))
    win.on_failed('Traceback (most recent call last):\n  File "run-123456.py"\nValueError: 123456')
    assert [box.windowTitle() for box in boxes] == ["Could not read run", "Method",
                                                    "Processing failed"]
    assert "missing-保密项目1.mzML" in boxes[0].text() and "gone-保密项目1.yaml" in boxes[1].text()
    assert 'File "run-保密项目1.py"' in boxes[2].text()
    assert not [box.text() for box in boxes if "123456" in box.text()]
    # a method chosen later is aliased as it is loaded too
    win.on_method_changed(str(method_file))
    assert (win.method.name, win.method.instrument.kind) == ("M-保密项目1", "tof 保密项目1")


def test_gui_command_and_launch_take_the_aliases(qtbot, tmp_path, monkeypatch, capsys):
    """`lcmsdeconv gui --alias ...` hands its pairs to the application, and launch() prints an
    error that stops it from starting (a method that is not there) aliased."""
    import sys

    from click.testing import CliRunner

    import lcmsdeconv.gui.app as app
    from lcmsdeconv.aliases import ENV_VAR, Aliases
    from lcmsdeconv.cli import main

    given = {}
    monkeypatch.setattr(app, "launch", lambda *args, **kw: given.update(kw) or 0)
    res = CliRunner().invoke(main, ["gui", "--alias", "123456=保密项目1"], env={ENV_VAR: None})
    assert res.exit_code == 0, res.output
    assert given["aliases"].pairs == {"123456": "保密项目1"}
    monkeypatch.undo()

    monkeypatch.setattr(sys, "excepthook", sys.excepthook)  # restored after the test
    missing = tmp_path / "nowhere-123456" / "method-123456.yaml"
    with pytest.raises(FileNotFoundError) as err:
        app.launch(None, str(missing), aliases=Aliases.parse("123456=保密项目1"))
    sys.excepthook(err.type, err.value, err.tb)  # as Python does, where no one catches it
    printed = capsys.readouterr().err
    assert "nowhere-保密项目1/method-保密项目1.yaml" in printed and "123456" not in printed


def test_an_alias_problem_is_shown_in_a_dialog(qtbot, tmp_path, monkeypatch):
    """Started without a console (pythonw from a shortcut: no stderr), the application shows an
    alias file that cannot be used in a dialog and does not open its window, through launch()
    and `lcmsdeconv gui` alike; an alias file holding no pair is shown in a dialog too, and the
    window opens."""
    import sys

    from click.testing import CliRunner
    from PySide6.QtWidgets import QApplication, QMessageBox

    import lcmsdeconv.gui.app as app
    from lcmsdeconv.aliases import ENV_VAR
    from lcmsdeconv.cli import main

    boxes, opened = [], []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: boxes.append(
        (box.icon(), box.windowTitle(), box.text())) or 0)
    monkeypatch.setattr(app.MainWindow, "show", lambda win: opened.append(win))
    monkeypatch.setattr(QApplication, "exec", lambda self: 0)
    monkeypatch.setattr(sys, "stderr", None)
    missing = tmp_path / "aliases.txt"
    monkeypatch.setenv(ENV_VAR, f'"{missing}"')  # quoted, as Explorer's "Copy as path" gives it
    assert app.launch() == 1 and not opened
    remedy = ("\n\nThe application was not started: correct the alias pairs (--alias, "
              f"--alias-file, or the {ENV_VAR} environment variable and the file it names) and "
              "start it again.")
    assert boxes == [(QMessageBox.Icon.Critical, "lcmsdeconv: name aliases",
                      f"{ENV_VAR}: alias file {missing}: not found{remedy}")]
    boxes.clear()
    monkeypatch.undo()
    monkeypatch.setattr(QMessageBox, "exec", lambda box: boxes.append(
        (box.icon(), box.windowTitle(), box.text())) or 0)
    monkeypatch.setattr(app.MainWindow, "show", lambda win: opened.append(win))
    monkeypatch.setattr(QApplication, "exec", lambda self: 0)
    res = CliRunner().invoke(main, ["gui", "--alias-file", str(missing)], env={ENV_VAR: None})
    assert res.exit_code == 1 and not opened
    assert boxes[0][0] == QMessageBox.Icon.Critical
    assert boxes[0][2] == f"alias file {missing}: not found{remedy}"
    boxes.clear()
    res = CliRunner().invoke(main, ["gui", "--alias", "123456"], env={ENV_VAR: None})
    assert res.exit_code == 1 and not opened  # a pair given with --alias: no file is to blame
    assert boxes == [(QMessageBox.Icon.Critical, "lcmsdeconv: name aliases",
                      f"--alias #1: no '=' (expected OLD=NEW){remedy}")]
    boxes.clear()
    missing.write_text("# 123456=保密项目1\n", encoding="utf-8")  # comments only
    monkeypatch.setenv(ENV_VAR, str(missing))
    assert app.launch() == 0 and len(opened) == 1
    assert boxes == [(QMessageBox.Icon.Warning, "lcmsdeconv: name aliases",
                      f"alias file {missing} holds no pair (its lines are blank or comments): "
                      "no name is aliased")]


# ------------------------------------------------------------------ polarity (lcmsdeconv 0.1.3)
def _bands(n=30, polarity=-1, tagged=True, name="bands"):
    """A small TIC-only run: one band at 0.25 min."""
    t = np.arange(n) / 60.0
    tic = 1000.0 + 2e4 * np.exp(-0.5 * ((t - 0.25) / 0.05) ** 2)
    return Run([Spectrum(np.array([1000.0, 1001.0]), np.array([y, y / 2]), rt=float(x), index=i,
                         polarity=polarity, polarity_tagged=tagged)
                for i, (x, y) in enumerate(zip(t, tic))], name=name)


@pytest.fixture
def quick(monkeypatch):
    """process_run as the window's worker calls it, with the deconvolution patched out."""
    import lcmsdeconv.gui.app as app
    import lcmsdeconv.process as process
    from lcmsdeconv.core.model import FrameResult

    real = process.process_run
    monkeypatch.setattr(process, "deconvolve_spectrum", lambda spec, *a, **k:
                        FrameResult(spec.rt, spec.polarity, []))
    monkeypatch.setattr(app, "process_run", lambda run, method, **kw: real(
        run, method, predictor=object(), assume_polarity=kw.get("assume_polarity")))


def _boxes(monkeypatch, click=None):
    """QMessageBox.exec patched: the boxes shown are kept, and the button whose text starts
    with ``click`` is clicked."""
    from PySide6.QtWidgets import QMessageBox

    shown = []

    def exec_(box):
        shown.append((box.windowTitle(), box.text(), [b.text() for b in box.buttons()]))
        for b in box.buttons():
            if click and b.text().startswith(click):
                b.click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", exec_)
    return shown


def test_untagged_scans_show_the_choice_and_how_they_are_read(qtbot, tmp_path):
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.gui.app import MainWindow
    from lcmsdeconv.io.mzml_writer import write_mzml

    untagged = write_mzml(_bands(tagged=False), tmp_path / "untagged.mzML")
    tagged = write_mzml(_bands(), tmp_path / "tagged.mzML")
    win = MainWindow(method_name="iprp_neg_oligo")
    qtbot.addWidget(win)
    win.load_run(str(untagged))
    assert not win.polarity_box.isHidden() and win.polarity_box.currentData() is None
    assert [win.polarity_box.itemData(i) for i in range(win.polarity_box.count())] == [
        None, "positive", "negative", "cycle"]
    # nothing is read as positive by default: the polarity is not stated until it is chosen
    assert win.statusBar().currentMessage() == (
        "untagged.mzML: 30 frames, polarities []; 30 without a polarity tag (polarity not "
        "stated)")
    assert win.warn_text.toPlainText().startswith(
        "30 of this run's 30 MS scans carry no polarity tag. The run is processed only once their "
        "polarity is stated")
    assert "(no polarity tag, polarity not stated)" in win.spectrum_plot.plotItem.titleLabel.text
    win.polarity_box.setCurrentIndex(win.polarity_box.findData("negative"))
    assert win.statusBar().currentMessage().endswith("(read as negative)")
    assert "(no polarity tag, read as negative)" in win.spectrum_plot.plotItem.titleLabel.text
    win.polarity_box.setCurrentIndex(win.polarity_box.findData("cycle"))
    assert win.statusBar().currentMessage().endswith("(read from the switching cycle)")
    # as the method says: the method's acquisition.assume_polarity
    win.polarity_box.setCurrentIndex(0)
    method = Method.load("iprp_neg_oligo")
    method.acquisition.assume_polarity = "negative"
    method.to_yaml(tmp_path / "states-negative.yaml")
    win.on_method_changed(str(tmp_path / "states-negative.yaml"))
    assert win.statusBar().currentMessage().endswith("(read as negative)")
    # a run whose scans are all tagged: no choice, no note, the status as before
    win.load_run(str(tagged))
    assert win.polarity_box.isHidden() and win.warn_text.toPlainText() == ""
    assert win.statusBar().currentMessage() == "tagged.mzML: 30 frames, polarities [-1]"
    assert win.spectrum_plot.plotItem.titleLabel.text.endswith("min (-)")


def test_a_refused_run_offers_the_remedy_and_is_processed_with_it(qtbot, tmp_path, monkeypatch,
                                                                  quick):
    from lcmsdeconv.gui.app import MainWindow
    from lcmsdeconv.io.mzml_writer import write_mzml

    path = write_mzml(_bands(tagged=False), tmp_path / "untagged.mzML")
    shown = _boxes(monkeypatch, click="Read the untagged scans as negative")
    win = MainWindow(method_name="iprp_neg_oligo")
    qtbot.addWidget(win)
    win.load_run(str(path))
    win.on_process()
    qtbot.waitUntil(lambda: win.result is not None, timeout=20000)
    title, text, buttons = shown[0]
    assert title == "Polarity" and "the run's 30 MS scans carry no polarity tag" in text
    assert "If the run was acquired in negative mode, state it" in text
    assert buttons == ["Read the untagged scans as negative", "Cancel"]
    assert win.polarity_box.currentData() == "negative" and not win.polarity_box.isHidden()
    assert win.result.polarity == {"tagged": {"positive": 0, "negative": 0}, "untagged": 30,
                                   "untagged_read_as": "negative", "stated": "option",
                                   "structure": "all"}


def test_a_run_of_either_polarity_offers_both(qtbot, tmp_path, monkeypatch, quick):
    """A method for every polarity (auto) on an untagged run: the polarity is the user's to
    choose, so both are offered; nothing is processed as positive by default."""
    from lcmsdeconv.gui.app import MainWindow
    from lcmsdeconv.io.mzml_writer import write_mzml

    path = write_mzml(_bands(tagged=False), tmp_path / "untagged.mzML")
    shown = _boxes(monkeypatch, click="Read the untagged scans as positive")
    win = MainWindow(method_name="polymer_pos")
    qtbot.addWidget(win)
    win.load_run(str(path))
    win.on_process()
    qtbot.waitUntil(lambda: win.result is not None, timeout=20000)
    title, text, buttons = shown[0]
    assert "State their polarity: --assume-polarity positive or negative" in text
    assert sorted(buttons) == ["Cancel", "Read the untagged scans as negative",
                               "Read the untagged scans as positive"]
    assert win.result.polarity["untagged_read_as"] == "positive"


def test_a_switching_run_that_lost_tags_is_read_from_its_cycle(qtbot, tmp_path, monkeypatch,
                                                               quick):
    from lcmsdeconv.gui.app import MainWindow
    from lcmsdeconv.io.mzml_writer import write_mzml

    t = np.arange(48) / 60.0
    tic = 1000.0 + 2e4 * np.exp(-0.5 * ((t - 0.4) / 0.05) ** 2)
    lost = {4, 7, 14, 19, 28, 31, 38, 43}  # at the positions of both polarities
    run = Run([Spectrum(np.array([1000.0, 1001.0]), np.array([y, y / 2]), rt=float(x), index=i,
                        polarity=1 if i % 2 == 0 else -1, polarity_tagged=i not in lost)
               for i, (x, y) in enumerate(zip(t, tic))], name="switching")
    path = write_mzml(run, tmp_path / "switching.mzML")
    shown = _boxes(monkeypatch, click="Read the untagged scans from the switching cycle")
    win = MainWindow(method_name="small_molecule_switching")
    qtbot.addWidget(win)
    win.load_run(str(path))
    assert win.statusBar().currentMessage().endswith(
        "polarities [-1, 1]; 8 without a polarity tag (polarity not stated)")
    win.on_process()
    qtbot.waitUntil(lambda: win.result is not None, timeout=20000)
    title, text, buttons = shown[0]
    assert "of both polarities" in text and "--assume-polarity cycle" in text
    assert buttons == ["Read the untagged scans from the switching cycle", "Cancel"]
    assert win.polarity_box.currentData() == "cycle"
    assert win.result.polarity["untagged_read_as"] == {"positive": 4, "negative": 4}
    assert win.result.polarity["structure"] == "cyclic"


def test_a_refusal_without_a_remedy_has_one_button(qtbot, tmp_path, monkeypatch, quick):
    from lcmsdeconv.gui.app import MainWindow
    from lcmsdeconv.io.mzml_writer import write_mzml

    path = write_mzml(_bands(polarity=1), tmp_path / "positive.mzML")
    shown = _boxes(monkeypatch)
    win = MainWindow(method_name="iprp_neg_oligo")
    qtbot.addWidget(win)
    win.load_run(str(path))
    win.on_process()
    qtbot.waitUntil(lambda: bool(shown), timeout=20000)
    title, text, buttons = shown[0]
    assert title == "Polarity" and "its 30 MS scans are tagged positive" in text
    assert buttons == ["OK"] and win.result is None and win.process_btn.isEnabled()


def test_a_waters_refusal_reads_the_function_that_holds_the_polarity(qtbot, tmp_path,
                                                                     monkeypatch, quick):
    import warnings

    from psims.mzml import MzMLWriter

    from lcmsdeconv.gui.app import MainWindow

    path = tmp_path / "switching.mzML"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with MzMLWriter(open(path, "wb"), close=True) as out:
            out.controlled_vocabularies()
            out.file_description(file_contents=["MS1 spectrum"])
            out.software_list([{"id": "psims", "params": ["custom unreleased software tool"]}])
            with out.run(id="run"):
                with out.spectrum_list(count=60):
                    for k in range(30):
                        for fn, pol in ((1, "positive scan"), (2, "negative scan")):
                            y = 1000.0 + 2e4 * np.exp(-0.5 * ((k / 60 - 0.25) / 0.05) ** 2)
                            out.write_spectrum(
                                np.array([1000.0, 1001.0]), np.array([y, y / 2]),
                                id=f"function={fn} process=0 scan={k + 1}", polarity=pol,
                                centroided=True, scan_start_time=k / 60 + 0.005 * fn,
                                scan_window_list=[(400.0, 2000.0)],
                                params=["MS1 spectrum", {"ms level": 1}])
    shown = _boxes(monkeypatch, click="Read Waters function 2")
    win = MainWindow(method_name="iprp_neg_oligo")
    qtbot.addWidget(win)
    win.load_run(str(path))
    assert win.run.meta["function"] == 1
    win.on_process()
    qtbot.waitUntil(lambda: win.result is not None, timeout=20000)
    assert shown[0][2] == ["Read Waters function 2", "Cancel"]
    assert "function 2 holds 30 negative scans" in shown[0][1]
    assert win.run.meta["function"] == 2 and win.run.polarities == [-1]
    assert win.result.regions and {r.polarity for r in win.result.regions} == {-1}


def test_the_refusal_is_shown_aliased(qtbot, monkeypatch):
    from lcmsdeconv.aliases import Aliases
    from lcmsdeconv.core.polarity import PolarityError
    from lcmsdeconv.gui.app import MainWindow

    shown = _boxes(monkeypatch)
    win = MainWindow(aliases=Aliases.parse("123456=保密项目1"))
    qtbot.addWidget(win)
    win.on_refused(PolarityError("run-123456: no negative scans", {"positive": 1, "negative": 0,
                                                                   "untagged": 0}))
    assert shown == [("Polarity", "run-保密项目1: no negative scans", ["OK"])]


def test_a_method_with_a_malformed_setting_is_shown_and_replaced(qtbot, tmp_path, monkeypatch):
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.gui.app import MainWindow

    method = Method.load("iprp_neg_oligo")
    method.acquisition.assume_polarity = "negative"
    method.to_yaml(tmp_path / "m.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text((tmp_path / "m.yaml").read_text().replace("assume_polarity: negative",
                                                             "assume_polarity: neg"))
    shown = _boxes(monkeypatch)
    win = MainWindow(method_name=str(bad))
    qtbot.addWidget(win)
    assert win.method.name == "rplc_pos_protein"
    assert shown[0][0] == "Method" and "acquisition.assume_polarity must be" in shown[0][1]
    assert "rplc_pos_protein is loaded instead" in shown[0][1]


def test_the_species_table_shows_both_masses_and_why_one_is_missing(qtbot):
    """The primary (average) mass, the monoisotopic mass beside it, a dash where there is none and
    the reason as its tooltip; where some primary mass is monoisotopic, the average mass gets a
    column of its own."""
    from PySide6.QtCore import Qt

    from lcmsdeconv.gui.app import MainWindow, species_columns

    win = MainWindow()
    qtbot.addWidget(win)
    why = "the isotopes are not resolved at its charge states"
    rows = [{"name": "main", "mass": 2845.43, "mass_type": "average", "mass_average": 2845.43,
             "mass_mono": 2843.6215, "mass_mono_reason": None},
            {"name": "impurity", "mass": 12001.5, "mass_type": "average",
             "mass_average": 12001.5, "mass_mono": None, "mass_mono_reason": why}]
    model = win.species_model
    model.set_columns(species_columns(rows))
    model.set_rows(rows)

    def headers():
        return [model.headerData(c, Qt.Horizontal) for c in range(model.columnCount())]

    assert headers()[:3] == ["Species", "Average mass (Da)", "Monoisotopic (Da)"]
    assert model.data(model.index(0, 2)) == "2,843.6215"
    assert model.data(model.index(1, 2)) == "—"
    assert model.data(model.index(1, 2), Qt.ToolTipRole) == why
    rows[0] |= {"mass": 2843.6215, "mass_type": "mono"}
    model.set_columns(species_columns(rows))
    model.set_rows(rows)
    assert headers()[:4] == ["Species", "Mass (Da)", "Monoisotopic (Da)", "Average (Da)"]
    assert model.data(model.index(0, 3)) == "2,845.43"


def test_the_merge_box_switches_the_primary_percent_and_the_form_rows(qtbot, monkeypatch, tmp_path):
    """Unticked, the identified adduct forms reported apart follow their parent as indented rows
    and the base form's percent is the primary column; ticked, the rows go, the all-forms percent
    is the primary and the warning that forms are listed unmerged goes; nothing is reprocessed,
    and the report exported follows the box."""
    from PySide6.QtCore import Qt

    from lcmsdeconv.gui.app import MainWindow
    from lcmsdeconv.process import MERGE_HINT

    from .test_adduct_forms import _method, _process_with, _species_for_run

    result = _process_with(monkeypatch, _method(), _species_for_run())
    win = MainWindow()
    qtbot.addWidget(win)
    win.on_processed(result)
    model = win.species_model

    def headers():
        return [model.headerData(c, Qt.Horizontal) for c in range(model.columnCount())]

    assert "% (base form, primary)" in headers() and "% (all forms)" in headers()
    # the merged amount beside the two areas of 0.1.2; a form row's counts in its parent's unless
    # a guard leaves it out
    col = headers().index("Area (merged)")
    assert headers()[col - 2:col + 2] == ["Area (base form)", "Area (all forms)", "Area (merged)",
                                          "% (base form, primary)"]
    for i in range(model.rowCount()):
        r = model.row_dict(i)
        kept_out = r.get("form_row") and ("contested" in r["annotation"]
                                          or "ambiguous" in r["annotation"])
        expected = 0.0 if kept_out else r["area_all_forms"] if r.get("form_row") else None
        if expected is not None:
            assert r["area_merged"] == expected
        assert model.data(model.index(i, col)) == f"{r['area_merged']:,.0f}"
    names = [model.row_dict(i).get("name") for i in range(model.rowCount())]
    assert any(n.strip().startswith("+K form of") for n in names)
    assert any(n.strip().startswith("+TEA form of") for n in names)
    assert MERGE_HINT in win.warn_text.toPlainText()
    win.merge_box.setChecked(True)
    assert result.adduct_forms_merged and result.adduct_forms_merge_from == "desktop application"
    assert "% (all forms, primary)" in headers()
    assert model.rowCount() == len(result.impurities)  # the form rows hidden
    assert all(r["percent"] == r["percent_merged"] for r in result.impurities)
    assert MERGE_HINT not in win.warn_text.toPlainText()
    from lcmsdeconv.report.html import build_report

    html = build_report(result, tmp_path / "report.html", plots=False).read_text(encoding="utf-8")
    assert "% (all forms, primary)" in html
    win.merge_box.setChecked(False)
    assert not result.adduct_forms_merged and model.rowCount() > len(result.impurities)


def test_the_split_box_shows_split_species_as_their_parent_s_form(qtbot, monkeypatch, tmp_path):
    """A species split from an adduct form by its elution profile: the "Isobaric with" column
    names the form and its parent; the box "Show split species as part of their parent's form"
    (enabled where the run split something) takes the split species' row away and adds its
    amount to the parent's form, nothing reprocessed, and back; the report exported follows it."""
    from PySide6.QtCore import Qt

    from lcmsdeconv.gui.app import MainWindow

    from .test_isobaric import _process, _rendered

    run, species = _rendered()
    result = _process(monkeypatch, species, run)
    split = next(s for s in result.species if s.isobaric_with is not None)
    win = MainWindow()
    qtbot.addWidget(win)
    assert not win.split_box.isEnabled() and not win.split_box.isChecked()
    win.on_processed(result)
    assert win.split_box.isEnabled()
    model = win.species_model
    headers = [model.headerData(c, Qt.Horizontal) for c in range(model.columnCount())]
    assert "Isobaric with" in headers
    col = headers.index("Isobaric with")
    rows = [model.row_dict(i) for i in range(model.rowCount())]
    i = next(k for k, r in enumerate(rows) if r.get("id") == split.id)
    assert model.data(model.index(i, col)) == "+TPAO form of 8,000.00"
    n = model.rowCount()
    win.split_box.setChecked(True)
    assert result.isobaric_split["view"] == "as forms"
    assert result.isobaric_split["view_set_by"] == "desktop application"
    assert split.id not in {model.row_dict(k).get("id") for k in range(model.rowCount())
                            if not model.row_dict(k).get("form_row")}
    from lcmsdeconv.report.html import build_report

    html = build_report(result, tmp_path / "report.html", plots=False).read_text(encoding="utf-8")
    assert "shown here as part of their parents' forms" in html
    win.split_box.setChecked(False)
    assert result.isobaric_split["view"] == "split" and model.rowCount() == n
