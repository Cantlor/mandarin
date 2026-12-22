"""Проверяем случаи, когда простая сумма операций даёт ложное совпадение."""
from pathlib import Path
import sqlite3
import tempfile
import unittest
from fastapi.testclient import TestClient

from app import create_app


class ReconciliationTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / 'example.sqlite3'
        self.api = self.enterContext(TestClient(create_app(self.path), base_url="http://127.0.0.1"))
        self.revision = 0

    def command(self, action, store=1, **options):
        result = self.api.post('/api/' + action, json={
            'store': store, 'revision': self.revision, **options,
        })
        self.assertEqual(200, result.status_code, result.text[:200])
        self.revision = result.json()['state']['revision']

    def review(self, store=1):
        return self.api.get('/api/audit', params={'store': store}).json()

    def corrupt_test_copy(self, sql):
        db = sqlite3.connect(self.path)
        try:
            with db:
                db.executescript(sql)
        finally:
            db.close()

    def test_intermediate_cash(self):
        self.corrupt_test_copy('UPDATE ledger SET cash_after=cash_after+10 WHERE id=2;')
        self.assertFalse(self.review()['ok'])

    def test_intermediate_stock(self):
        self.corrupt_test_copy("UPDATE ledger SET stock_after=99 WHERE sku='apple';")
        self.assertFalse(self.review()['ok'])

    def test_mispriced_receipt(self):
        self.command('sell')
        self.corrupt_test_copy("UPDATE ledger SET unit_price=44 WHERE kind='sale';")
        self.assertFalse(self.review()['ok'])

    def test_incorrect_sale_count(self):
        self.corrupt_test_copy("UPDATE stores SET served=10 WHERE id=1;")
        self.assertFalse(self.review()['ok'])

    def test_financial_identity_after_draw(self):
        for _ in range(7):
            self.command('sell')
        self.command('withdraw', amount=329)
        data = self.review()
        self.assertTrue(data['ok'])
        self.assertEqual(data['inventory_cost'], 5340-11*150-2*90-190)
        self.assertEqual(data['assets_plus_draws'], 25000+1330)
        self.assertEqual(data['funding_plus_profit'], 25000+1330)

    def test_profit_error_in_both_totals(self):
        self.command('sell')
        self.corrupt_test_copy("""UPDATE stores SET earned=earned+1 WHERE id=1;
                                  UPDATE ledger SET profit=profit+1 WHERE kind='sale';""")
        self.assertFalse(self.review()['ok'])

    def test_unbalanced_transfer_even_if_store_balances_match(self):
        self.command('auto', enabled=True, low=2, target=5)
        self.command('advance', days=1)
        self.command('grow')
        self.command('advance', days=7)
        self.command('grow')
        self.assertTrue(self.review(2)['ok'])
        self.corrupt_test_copy("""
            UPDATE ledger SET amount=amount+10 WHERE kind='transfer_in';
            UPDATE ledger SET cash_after=cash_after+10 WHERE store=2;
            UPDATE stores SET cash=cash+10 WHERE id=2;
        """)
        self.assertFalse(self.review(2)['ok'])
        self.assertFalse(self.review(1)['ok'])

    def test_busy_writer_returns_retryable_response(self):
        import unittest.mock
        original = sqlite3.connect
        writer = original(self.path)
        writer.execute('BEGIN IMMEDIATE')
        self.addCleanup(writer.close)

        def connect_immediate(*args, **kwargs):
            kwargs['timeout'] = 0
            return original(*args, **kwargs)

        with unittest.mock.patch('game.sqlite3.connect', side_effect=connect_immediate):
            res = self.api.post('/api/sell', json={'store': 1, 'revision': 0})
        self.assertEqual(503, res.status_code)
        self.assertEqual('1', res.headers['retry-after'])
        self.assertEqual(self.api.get('/api/state').json()['queue'], 12)
