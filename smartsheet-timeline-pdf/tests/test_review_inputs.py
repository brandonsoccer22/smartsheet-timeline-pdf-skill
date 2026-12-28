import unittest

from scripts.review_inputs import review


class InputReviewTests(unittest.TestCase):
    def setUp(self):
        names = ['Task Name', 'Start', 'Finish', 'Predecessors']
        self.sheet = {
            'sheetId': 1,
            'metadata': {'filtersApplied': 'None', 'isSampled': False,
                         'columnsSelected': ', '.join(names), 'rowsInSheet': 3},
            'availableColumns': [
                {'index': i, 'title': name, 'type': 'PREDECESSOR' if i == 3 else 'TEXTNUMBER'}
                for i, name in enumerate(names)
            ],
            'rows': [
                {'rowId': 30, 'rowNumber': 3, 'cells': [{'columnIndex': 0, 'value': 'Install'},
                                                         {'columnIndex': 3, 'value': '2FS'}],
                 'predecessors': [{'rowId': 20, 'rowNumber': 2}]},
                {'rowId': 10, 'rowNumber': 1, 'cells': [{'columnIndex': 0, 'value': 'Overview'}],
                 'predecessors': None},
                {'rowId': 20, 'rowNumber': 2, 'cells': [{'columnIndex': 0, 'value': 'Order'},
                                                         {'columnIndex': 1, 'value': '2027-03-02T08:00:00Z'}],
                 'predecessors': None},
            ],
        }

    def test_distinguishes_downstream_links_from_other_blanks(self):
        result = review(self.sheet, 1)
        order, = [line for line in result.splitlines() if 'Order' in line]
        self.assertIn('2027-03-02 to missing', order)
        self.assertIn('drives row 3', order)
        self.assertGreater(result.index('Overview'), result.index('Order'))
        self.assertNotIn('Install', result)

    def test_cannot_treat_missing_links_as_input_dates(self):
        self.sheet['rows'][0]['predecessors'] = None
        with self.assertRaises(ValueError):
            review(self.sheet, 1)

    def test_check_source_and_native_predecessor_type(self):
        with self.assertRaises(ValueError):
            review(self.sheet, 2)
        self.sheet['availableColumns'][3]['type'] = 'TEXTNUMBER'
        with self.assertRaises(ValueError):
            review(self.sheet, 1)

    def test_reject_partial_or_inconsistent_dependencies(self):
        self.sheet['metadata']['isSampled'] = True
        with self.assertRaises(ValueError):
            review(self.sheet, 1)
        self.sheet['metadata']['isSampled'] = False
        self.sheet['rows'][0]['predecessors'][0]['rowNumber'] = 1
        with self.assertRaises(ValueError):
            review(self.sheet, 1)
