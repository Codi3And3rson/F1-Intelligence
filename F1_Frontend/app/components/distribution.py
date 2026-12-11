"""Readable, exact-value view of the engine's complete rank distribution."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView


class PositionDistribution(QTableWidget):
    def __init__(self):
        super().__init__(0, 0)
        self.setAccessibleName('Forecast position probabilities')
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSortingEnabled(False)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.horizontalHeader().setDefaultSectionSize(66)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.setMinimumHeight(180)

    def clear_report(self):
        self.clear()
        self.setRowCount(0)
        self.setColumnCount(0)

    def show_results(self, rows):
        self.clear_report()
        self.setRowCount(len(rows))
        self.setColumnCount(len(rows))
        self.setHorizontalHeaderLabels([f'P{i + 1}' for i in range(len(rows))])
        self.setVerticalHeaderLabels([row['driver'] for row in rows])
        for i, row in enumerate(rows):
            self.verticalHeaderItem(i).setToolTip(f"{row['driver']} · {row['team']}")
            for j, probability in enumerate(row['position_probabilities']):
                percentage = probability * 100
                display = '<0.1' if 0 < percentage < .1 else f'{percentage:.1f}'
                item = QTableWidgetItem(display)
                item.setData(Qt.ItemDataRole.UserRole, probability)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setToolTip(f"{row['driver']} · {row['team']}\nP{j + 1}: {percentage:.8g}%")
                # A fixed absolute scale keeps colors comparable between reports.
                intensity = probability ** .5
                low, high = (25, 35, 48), (23, 110, 122)
                item.setBackground(QColor(*[round(a + (b - a) * intensity) for a, b in zip(low, high)]))
                item.setForeground(QColor('#FFFFFF'))
                self.setItem(i, j, item)
