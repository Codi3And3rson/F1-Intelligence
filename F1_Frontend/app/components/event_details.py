"""Retrospective source metadata for the selected historical event."""
import json
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QSplitter, QTableWidgetItem
from app.components.widgets import label, table, text_area


def known(value):
    return 'Unknown' if value is None or value == '' else str(value)


def populate(widget, rows):
    widget.setSortingEnabled(False)
    widget.clearContents()
    widget.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            item = QTableWidgetItem(known(value))
            item.setToolTip(known(value))
            widget.setItem(i, j, item)


class EventDetails(QWidget):
    def __init__(self):
        super().__init__()
        self.metadata = {}
        self.sessions = []
        self.availability = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.event_title = label('Select an event for tyre nominations and data availability.', 'subheading')
        self.event_header=QHBoxLayout()
        self.event_header.addWidget(self.event_title,1)
        layout.addLayout(self.event_header)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        tyres = QWidget(); tyre_layout = QVBoxLayout(tyres)
        self.compounds = label('No event selected.', 'subheading')
        tyre_layout.addWidget(self.compounds)
        self.tyre_details = text_area()
        self.tyre_details.setAccessibleName('Tyre nomination source and publication details')
        tyre_layout.addWidget(self.tyre_details)
        self.tabs.addTab(tyres, 'Tyre nominations')

        coverage = QWidget(); coverage_layout = QVBoxLayout(coverage)
        self.coverage_note = label('Select an event. Counts describe the local inventory, not completeness or permission to use data.')
        coverage_layout.addWidget(self.coverage_note)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.session_table = table(['Session', 'Inventory status', 'F1DB rows', 'Jolpica entries',
                                    'Lap rows', 'OpenF1', 'FIA saved / indexed'])
        self.session_table.setAccessibleName('Selected event session data availability')
        for col, width in enumerate((75, 130, 75, 95, 70, 90, 135)):
            self.session_table.setColumnWidth(col, width)
        self.session_details = text_area()
        self.session_details.setAccessibleName('Session source notes')
        splitter.addWidget(self.session_table); splitter.addWidget(self.session_details)
        splitter.setSizes([700, 300]); coverage_layout.addWidget(splitter)
        self.tabs.addTab(coverage, 'Event data availability')
        self.session_table.itemSelectionChanged.connect(self.show_session)

        archive = QWidget(); archive_layout = QVBoxLayout(archive)
        archive_layout.addWidget(label('Archive-wide coverage and gaps. These statuses do not certify availability at the selected race.'))
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.availability_table = table(['Data group', 'Evidence state'])
        self.availability_table.setAccessibleName('Archive-wide data availability')
        self.availability_table.setColumnWidth(0, 280)
        self.availability_details = text_area()
        self.availability_details.setAccessibleName('Archive data availability evidence and gaps')
        splitter.addWidget(self.availability_table); splitter.addWidget(self.availability_details)
        splitter.setSizes([430, 570]); archive_layout.addWidget(splitter)
        self.tabs.addTab(archive, 'Archive availability')
        self.availability_table.itemSelectionChanged.connect(self.show_availability)

        self.source_details = text_area()
        self.source_details.setAccessibleName('Local metadata provenance and diagnostics')
        self.tabs.addTab(self.source_details, 'Sources')

    def set_metadata(self, metadata):
        self.metadata = metadata or {}
        self.availability = self.metadata.get('availability', [])
        populate(self.availability_table, [[r.get('future_use'), r.get('current_evidence_state')]
                                            for r in self.availability])
        if self.availability:
            self.availability_table.selectRow(0)
        else:
            self.availability_details.setPlainText('No archive availability inventory loaded. See Sources for file status.')
        sources = self.metadata.get('sources', {})
        diagnostics = self.metadata.get('diagnostics', [])
        intro = 'Local reference metadata only. Not connected to prediction inputs.\n'
        if not sources:
            intro += '\nMetadata was not supplied by this history report.\n'
        if diagnostics:
            intro += '\nRead/validation notices\n' + '\n'.join(diagnostics) + '\n'
        self.source_details.setPlainText(intro + '\nSource records\n' + json.dumps(sources, indent=2))
        self.set_event(None)

    def set_event(self, race):
        self.sessions = []
        populate(self.session_table, [])
        self.session_details.clear()
        if race is None:
            self.event_title.setText('Select an event for tyre nominations and data availability.')
            self.compounds.setText('No event selected.')
            self.tyre_details.clear()
            self.coverage_note.setText('Select an event. Page, filter and sort changes clear the previous selection.')
            return
        rid, year, round_number, race_date, circuit, _ = race[:6]
        event = self.metadata.get('events', {}).get(str(rid), {})
        nomination = event.get('tyre_nomination')
        name = (nomination.get('event') or circuit) if nomination else circuit
        self.event_title.setText(f'{year} · Round {round_number} · {name} · {race_date}')
        if nomination:
            self.compounds.setText('Hard '+known(nomination.get('hard'))+'  ·  Medium '+known(nomination.get('medium'))+'  ·  Soft '+known(nomination.get('soft')))
            timing = {'recorded_before_race_date': 'Recorded publication precedes the race date.',
                      'not_before_race_date': 'Recorded publication does not precede the race date.',
                      'unknown': 'Publication timing is unknown.'}.get(nomination.get('publication_timing'), 'Publication timing is unknown.')
            self.tyre_details.setPlainText(
                'Pirelli supplier nomination · F1-SRC-043 · local factual reference\n'
                f"Published (UTC): {known(nomination.get('published_at_utc'))}\n"
                f"Published (local): {known(nomination.get('published_local'))} · {known(nomination.get('publisher_timezone'))}\n"
                f"{timing} A separate forecast cutoff has not been verified.\n\n"
                'Supplier declarations only. Actual stint usage, compound life, grip and degradation are not measured here.\n\n'
                f"Source: {known(nomination.get('source_url'))}")
        else:
            self.compounds.setText('No matched local tyre nomination.')
            self.tyre_details.setPlainText('No validated nomination is available for this event in the loaded local reference. '
                                          'This does not mean the supplier made no nomination. See Sources for missing or invalid files.')
        self.sessions = event.get('sessions', [])
        statuses={'results_present':'Results present','indexed_only':'Indexed only','reported_cancelled':'Reported cancelled'}
        populate(self.session_table, [[r.get('session'), statuses.get(r.get('acquisition_status'),r.get('acquisition_status')), r.get('f1db_result_rows'),
                                       r.get('jolpica_entry_rows'), r.get('jolpica_nondeleted_lap_rows'),
                                       'Index only' if (r.get('openf1_telemetry') or '').startswith('indexed_session_only') else r.get('openf1_telemetry'),
                                       f"{known(r.get('fia_files_saved_verified'))} / {known(r.get('fia_files_indexed'))}"]
                                      for r in self.sessions])
        if self.sessions:
            self.coverage_note.setText(f'{len(self.sessions)} local session records. Unknown is distinct from zero; an index is not a downloaded payload.')
            self.session_table.selectRow(0)
        else:
            self.coverage_note.setText('No matched session inventory for this event. Data availability is unknown; this is not evidence of absence.')

    def show_session(self):
        row = self.session_table.currentRow()
        if not 0 <= row < len(self.sessions):
            self.session_details.clear(); return
        record = self.sessions[row]
        fields = [('Session', 'session'), ('Inventory status', 'acquisition_status'),
                  ('Raw car/position telemetry', 'raw_car_position_telemetry'),
                  ('OpenF1 coverage', 'openf1_telemetry'), ('Permitted usage', 'permitted_usage'),
                  ('Evidence note', 'evidence_note'), ('Source independence', 'source_independence'),
                  ('Publisher reference', 'publisher_reference'), ('Indexed start (UTC)', 'openf1_start_utc')]
        self.session_details.setPlainText('\n\n'.join(f'{title}: {known(record.get(key))}' for title,key in fields)
                                          + '\n\nCounts and status are inventory claims, not independent source validation. '
                                          'Raw telemetry and restricted material are not loaded into the model.')

    def show_availability(self):
        row = self.availability_table.currentRow()
        if not 0 <= row < len(self.availability):
            self.availability_details.clear(); return
        record = self.availability[row]
        fields = [('Data group', 'future_use'), ('Evidence state', 'current_evidence_state'),
                  ('Local evidence', 'locally_verified_basis'), ('Source IDs', 'source_ids'),
                  ('Outstanding gap', 'outstanding_gap'), ('Cutoff / usage caution', 'cutoff_or_usage_caution')]
        self.availability_details.setPlainText('\n\n'.join(f'{title}: {known(record.get(key))}' for title,key in fields))
