"""Einstellungsfläche und -dialog mit Übernehmen, OK und Abbrechen."""

from __future__ import annotations

from PySide6.QtCore import QStringListModel, Qt, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCompleter,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.diagnostics import Diagnostic, Severity
from ..core.registry import TypeRegistry
from ..session import SettingsSession, SubmissionReport
from ..widgets import InfoLabel, StatusLabel
from .view import SettingsView


class SettingsPanel(QWidget):
    """Ansicht mit Suche, Diagnosehinweis und Übernahmeleiste – auch einbettbar.

    Das Schließen der Fläche beendet die Sitzung nicht: Laufende Übermittlungen
    werden weiter korrekt zugeordnet.
    """

    accepted = Signal()
    rejected = Signal()

    def __init__(
        self,
        session: SettingsSession,
        registry: TypeRegistry,
        parent: QWidget | None = None,
        *,
        diagnostics: list[Diagnostic] | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self._diagnostics = list(diagnostics or [])
        self._awaiting: SubmissionReport | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        self.banner = InfoLabel("", self, style="warning")
        layout.addWidget(self.banner)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText("Einstellung suchen … (Strg+F)")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        self.view = SettingsView(session, registry, self)
        layout.addWidget(self.view, 1)

        bar = QHBoxLayout()
        self.status = StatusLabel(self)
        bar.addWidget(self.status, 1)
        self.reload_button = QPushButton("Neu laden", self)
        self.ok_button = QPushButton("OK", self)
        self.cancel_button = QPushButton("Abbrechen", self)
        self.apply_button = QPushButton("Übernehmen", self)
        self.reload_button.setToolTip("Werte und Metadaten neu abrufen; Entwürfe bleiben erhalten")
        self.cancel_button.setToolTip("Nicht eingereichte Entwürfe verwerfen; bereits Übernommenes bleibt bestehen")
        for button, handler in (
            (self.reload_button, lambda: self.session.reload()),
            (self.ok_button, self.accept),
            (self.cancel_button, self.reject),
            (self.apply_button, self.apply),
        ):
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, h=handler: h())
            bar.addWidget(button)
        layout.addLayout(bar)

        self._search_map: dict[str, str] = {}
        self._completer_model = QStringListModel(self)
        completer = QCompleter(self._completer_model, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.activated[str].connect(self._jump)
        self.search.setCompleter(completer)
        self.search.returnPressed.connect(lambda: self._jump(self.search.text()))
        shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.search.setFocus)

        session.submission_finished.connect(self._on_finished)
        self.view.pending_input_changed.connect(self._update_buttons)
        session.state_changed.connect(lambda _: self._update_buttons())
        session.access_changed.connect(lambda _: self._update_buttons())
        session.busy_changed.connect(lambda _: self._update_buttons())
        session.diagnostics_changed.connect(self._update_banner)
        session.structure_changed.connect(lambda _: self._update_search())
        self._update_search()
        self._update_banner()
        self._update_buttons()

    # -- Suche -----------------------------------------------------------------------------
    def _update_search(self) -> None:
        self._search_map = {
            f"{e.title} — {e.path}": e.id for e in self.session.tree.walk() if e.family not in ("info",) and e.parent is not None
        }
        self._completer_model.setStringList(sorted(self._search_map))

    def _jump(self, text: str) -> None:
        target = self._search_map.get(text)
        if target is None:
            needle = text.strip().casefold()
            target = next((i for label, i in self._search_map.items() if needle and needle in label.casefold()), None)
        if target is not None and not self.view.navigate_to(target):
            self.status.show_message("Dieses Element ist derzeit ausgeblendet", "info")

    # -- Anzeige -----------------------------------------------------------------------------
    def _update_banner(self) -> None:
        serious = [
            d
            for d in [*self._diagnostics, *self.session.diagnostics]
            if d.severity is Severity.ERROR or d.code == "override-rejected"
        ]
        lines = [str(d) for d in serious[:4]]
        if len(serious) > 4:
            lines.append(f"… und {len(serious) - 4} weitere")
        self.banner.set_text("\n".join(lines), "error" if lines else "plain")
        self.banner.setVisible(bool(lines))

    def _update_buttons(self) -> None:
        pending = [e for e in self.session.drafts() if e.apply != "explicit"]
        self.apply_button.setEnabled((bool(pending) or self.view.has_pending_input()) and self._awaiting is None)
        self.ok_button.setEnabled(self._awaiting is None)
        if self.session.busy:
            self.status.show_message("Vorgang läuft …", "busy")
        elif self.status.role() == "busy":
            self.status.show_message("")

    # -- Übernahme -----------------------------------------------------------------------------
    def apply(self) -> SubmissionReport:
        if invalid := self.view.commit_editors():
            report = SubmissionReport(invalid=invalid, finished=True)
            self._on_finished(report)
            return report
        return self.session.submit()

    def accept(self) -> None:
        """Übernimmt und schließt, sobald alle Adapter bestätigt haben."""
        report = self.apply()
        if report.finished:
            self._close_if_done(report)
        else:
            self._awaiting = report
            self._update_buttons()

    def reject(self) -> None:
        self._awaiting = None
        self.session.discard_all()
        self._update_buttons()
        self.rejected.emit()

    def _on_finished(self, report: SubmissionReport) -> None:
        role = "success" if report.ok else "error" if report.invalid or report.failed else "warning"
        if not report.results and not report.invalid and not report.withheld:
            role = "info"
        awaited = report is self._awaiting
        if awaited:
            self._awaiting = None
        self._update_buttons()
        self.status.show_message(report.summary(), role)
        if awaited:
            self._close_if_done(report)
        elif report.invalid:
            self.view.navigate_to(report.first_problem)

    def _close_if_done(self, report: SubmissionReport) -> None:
        if report.invalid or report.failed:
            self.view.navigate_to(report.first_problem)
            return
        remaining = self.session.drafts()
        if remaining:
            fresh = [e for e in remaining if e.apply != "explicit" and e.id not in report.withheld]
            if fresh:
                self.status.show_message("Es gibt neuere, noch nicht übernommene Änderungen", "warning")
                return
            names = ", ".join(e.title for e in remaining[:5])
            if not self.confirm_discard(f"Nicht übernommene Entwürfe verwerfen und schließen?\n\n{names}"):
                self.view.navigate_to(remaining[0].id)
                return
            self.session.discard_all()
        self.accepted.emit()

    def confirm_discard(self, text: str) -> bool:
        return self.view.confirm(text)


class SettingsDialog(QDialog):
    """Gemeinsamer Einstellungsdialog."""

    def __init__(
        self,
        session: SettingsSession,
        registry: TypeRegistry,
        parent: QWidget | None = None,
        *,
        diagnostics: list[Diagnostic] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(session.tree.title)
        self.resize(900, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.panel = SettingsPanel(session, registry, self, diagnostics=diagnostics)
        layout.addWidget(self.panel)
        self.panel.accepted.connect(self._accepted)
        self.panel.rejected.connect(self._rejected)

    def _accepted(self) -> None:
        super().accept()

    def _rejected(self) -> None:
        super().reject()

    def accept(self) -> None:
        self.panel.accept()

    def reject(self) -> None:  # auch Esc
        self.panel.reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.isVisible():
            self.panel.reject()
        event.accept()
