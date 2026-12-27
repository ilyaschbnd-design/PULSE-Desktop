import unittest
import app as pulse

class PairingTests(unittest.TestCase):
    def setUp(self):
        self.client = pulse.app.test_client()
        pulse.PHONE_SESSIONS.clear()

    def test_one_time_pair_and_phone_telemetry(self):
        connection = self.client.get('/api/desktop/connection')
        self.assertEqual(connection.status_code, 200)
        details = connection.get_json()
        self.assertTrue(details['pc_id'])
        self.assertTrue(details['pair_code'])
        self.assertTrue(details['qr_url'].startswith('pulse://pair?'))

        qr = self.client.get('/api/desktop/qr.png')
        self.assertEqual(qr.status_code, 200)
        self.assertEqual(qr.mimetype, 'image/png')

        paired = self.client.post('/api/pair', json={
            'code': details['pair_code'],
            'pc_id': details['pc_id'],
            'device': {'manufacturer': 'TestMaker', 'model': 'TestPhone', 'android_version': '15', 'app_version': '1.0.0'}
        })
        self.assertEqual(paired.status_code, 200)
        token = paired.get_json()['token']

        reused = self.client.post('/api/pair', json={
            'code': details['pair_code'], 'pc_id': details['pc_id'], 'device': {}
        })
        self.assertEqual(reused.status_code, 403)

        snapshot = self.client.get('/api/mobile/snapshot', headers={
            'X-PULSE-Token': token, 'User-Agent': 'PULSE-Android/1.0.0 Android'
        })
        self.assertEqual(snapshot.status_code, 200)
        payload = snapshot.get_json()
        self.assertEqual(payload['pc']['id'], details['pc_id'])
        self.assertIn('hardware', payload)

        phones = self.client.get('/api/desktop/phones').get_json()['phones']
        self.assertEqual(len(phones), 1)
        self.assertTrue(phones[0]['connected'])
        self.assertEqual(phones[0]['model'], 'TestPhone')

        revoked = self.client.post('/api/desktop/phones/revoke', json={'phone_id': phones[0]['phone_id']})
        self.assertEqual(revoked.status_code, 200)
        denied = self.client.get('/api/mobile/snapshot', headers={'X-PULSE-Token': token})
        self.assertEqual(denied.status_code, 401)

    def test_wrong_pc_id_cannot_pair(self):
        details = self.client.get('/api/desktop/connection').get_json()
        response = self.client.post('/api/pair', json={
            'code': details['pair_code'], 'pc_id': 'not-this-pc', 'device': {}
        })
        self.assertEqual(response.status_code, 403)

    def test_remote_stats_requires_a_paired_phone(self):
        response = self.client.get('/api/stats', environ_base={'REMOTE_ADDR': '192.168.1.50'})
        self.assertEqual(response.status_code, 403)

if __name__ == '__main__':
    unittest.main(verbosity=2)
