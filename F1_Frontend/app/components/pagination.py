"""Model-backed pagination with sorting over the complete filtered result set."""
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal


class PaginatedTableModel(QAbstractTableModel):
    page_changed = Signal()

    def __init__(self, headers, parent=None, page_size=100):
        super().__init__(parent)
        self.headers = tuple(headers)
        self.rows = []
        self.page_size = page_size
        self.current_page = 0
        self.sort_column = -1
        self.sort_order = Qt.SortOrder.AscendingOrder

    @property
    def total_rows(self):
        return len(self.rows)

    @property
    def page_count(self):
        return (self.total_rows + self.page_size - 1) // self.page_size

    @property
    def offset(self):
        return self.current_page * self.page_size

    def rowCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return min(self.page_size, max(0, self.total_rows - self.offset))

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def row_values(self, row):
        if not 0 <= row < self.rowCount():
            return None
        return self.rows[self.offset + row]

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.row_values(index.row())
        if row is None or not 0 <= index.column() < len(self.headers):
            return None
        value = row[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return '' if value is None else value
        if role == Qt.ItemDataRole.ToolTipRole:
            return '' if value is None else str(value)
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self.headers[section] if 0 <= section < len(self.headers) else None
        return self.offset + section + 1

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = [tuple(row) for row in rows]
        self.current_page = 0
        self._sort_rows()
        self.endResetModel()
        self.page_changed.emit()

    def set_page(self, page):
        page = max(0, min(page, max(0, self.page_count - 1)))
        if page == self.current_page:
            return
        self.beginResetModel()
        self.current_page = page
        self.endResetModel()
        self.page_changed.emit()

    def set_page_size(self, size):
        if type(size) is not int or size < 1:
            raise ValueError('Page size must be a positive integer')
        self.beginResetModel()
        self.page_size = size
        self.current_page = 0
        self.endResetModel()
        self.page_changed.emit()

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        if not 0 <= column < len(self.headers):
            return
        self.beginResetModel()
        self.sort_column = column
        self.sort_order = order
        self.current_page = 0
        self._sort_rows()
        self.endResetModel()
        self.page_changed.emit()

    def _sort_rows(self):
        if self.sort_column < 0:
            return
        column = self.sort_column
        present = [row for row in self.rows if row[column] is not None]
        missing = [row for row in self.rows if row[column] is None]

        def key(row):
            value = row[column]
            return (0, value) if isinstance(value, (int, float)) else (1, str(value).casefold())

        self.rows = sorted(present, key=key, reverse=self.sort_order == Qt.SortOrder.DescendingOrder) + missing
