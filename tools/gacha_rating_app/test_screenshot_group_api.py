"""Exercise desktop screenshot staging and confirmation in isolated directories."""
import base64
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import server
from test_service import document, handler


class InlineWorker:
    def submit(self, task, *args):
        task(*args)


def upload(name, color, slot=None):
    buf = io.BytesIO()
    Image.new('RGB', (200, 400), color).save(buf, 'PNG')
    item = dict(name=name, data=base64.b64encode(buf.getvalue()).decode('ascii'))
    if slot:
        item['slot'] = slot
    return item


class ScreenshotGroupAPI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='synthetic-screenshots-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.multiple(server, DATA=self.root, WORKER=InlineWorker(),
                                         PENDING_IMAGES={}, JOBS={}, ENGINE=object()))
        self.addCleanup(server.close_image_previews)
        self.analyze = self.enterContext(patch('importer.analyze_image', side_effect=self.read))
        self.score = self.enterContext(patch('service.score_ledger', return_value={'scoredAxes': 4}))
        self.files = [upload('first.png', 'red', 'debut'), upload('extra.png', 'green', 'standard')]
        self.uids = {}

    def read(self, source, destination, *, engine, slot='debut'):
        destination.mkdir(parents=True, exist_ok=True)
        (destination/'ocr_raw.json').write_text('[]', encoding='utf-8')
        doc = document()
        doc['source_sha256'] = hashlib.sha256(source.read_bytes()).hexdigest()
        doc['identity'] = {'uid': self.uids.get(slot)}
        if slot == 'debut':
            doc['overview'] = {'character': {'N': 10}}
            doc['pools'][0]['evidence'] = {'sourceImage': str(source)}
        else:
            visit = {'total': 15, 'events': [{'at': 15, 'character': '黎风'}], 'rushBatches': []}
            doc.update(kind='special', pools=[], screenshotFamily=slot, overview={},
                       specialPools={slot: {'completeHistory': True, 'initialPity': 0, 'visits': [visit]}})
        return doc

    def start(self, files=None):
        status, body = handler('POST', '/api/import', {'files': self.files if files is None else files})
        self.assertEqual(status, 202, body)
        job_id = body['id']
        return job_id, handler('GET', '/api/jobs/' + job_id)[1]

    @staticmethod
    def respond(job_id, accepted):
        return handler('POST', '/api/import/confirm', {'id': job_id, 'accepted': accepted})

    def no_evidence(self):
        self.assertFalse(server.PENDING_IMAGES)
        self.assertFalse(list(self.root.iterdir()))
        self.assertFalse(any('preview' in j for j in server.JOBS.values()))
        self.assertNotIn('first.png', json.dumps(server.JOBS))
        self.assertNotIn('extra.png', json.dumps(server.JOBS))
        self.assertEqual(handler('GET', '/api/sessions'), (200, []))
        self.score.assert_not_called()

    def test_review_accepts_once_then_reopens_with_both_sources(self):
        job_id, job = self.start()
        self.assertEqual(job['status'], 'review')
        self.assertEqual([p['total'] for p in job['preview']], [10, 15])
        self.assertTrue(all(p['missingUid'] for p in job['preview']))
        self.assertFalse((self.root/job_id).exists())
        self.assertEqual(handler('GET', '/api/sessions'), (200, []))
        stage = next(self.root.iterdir())
        self.assertEqual(handler('GET', f'/data/{stage.name}/{job_id}/sources/01.png')[0], 403)
        timer = server.PENDING_IMAGES[job_id][2]
        code, result = self.respond(job_id, True)
        self.assertEqual(code, 200, result)
        self.assertEqual(result['status'], 'done')
        self.assertFalse(stage.exists())
        self.assertNotIn(job_id, server.PENDING_IMAGES)
        self.assertNotIn('preview', server.JOBS[job_id])
        timer.function(*timer.args)  # a timer already queued must not remove a committed record
        self.assertEqual(self.respond(job_id, True)[0], 400)
        code, saved = handler('GET', '/api/sessions/'+job_id)
        self.assertEqual(code, 200)
        self.assertEqual(saved['documents'], result['session']['documents'])
        for i, doc in enumerate(saved['documents']):
            self.assertTrue(doc['sameAccountConfirmed'])
            self.assertEqual(handler('GET', doc['sourceImage']),
                             (200, base64.b64decode(self.files[i]['data'])))
        self.assertFalse(saved['ledger']['issues'])
        self.assertEqual(self.score.call_args.args[0]['character']['specialPools']['standard']
                         ['visits'][0]['total'], 15)

    def test_cancel_and_invalid_acceptance_destroy_every_preview(self):
        for choice in (False, 'true', 1, None):
            with self.subTest(choice=choice):
                job_id, job = self.start()
                self.assertEqual(job['status'], 'review')
                self.assertEqual(self.respond(job_id, choice), (200, {'status': 'cancelled'}))
                self.assertEqual(self.respond(job_id, True)[0], 400)
                self.no_evidence()

    def test_idle_timeout_runs_without_another_request(self):
        with server.LOCK, patch.object(server, 'IMAGE_REVIEW_SECONDS', .02):
            job_id, _ = self.start()
            timer = server.PENDING_IMAGES[job_id][2]
        timer.join(timeout=5)
        self.assertFalse(timer.is_alive())
        self.no_evidence()
        self.assertEqual(self.respond(job_id, True)[0], 400)

    def test_late_accept_is_rejected_even_if_timer_has_not_run(self):
        job_id, _ = self.start()
        deadline = server.PENDING_IMAGES[job_id][1]
        with patch('server.time.monotonic', return_value=deadline+1):
            self.assertEqual(self.respond(job_id, True)[0], 400)
        self.no_evidence()

    def test_close_releases_multiple_pending_previews(self):
        self.start()
        self.start()
        self.assertEqual(len(server.PENDING_IMAGES), 2)
        server.close_image_previews()
        self.no_evidence()

    def test_duplicate_or_different_uids_never_commit(self):
        self.assertEqual(self.start([self.files[0], {**self.files[0], 'slot': 'standard'}])[1]['status'], 'error')
        self.analyze.assert_not_called()
        self.no_evidence()
        self.uids.update(debut='11111111', standard='22222222')
        job_id, job = self.start()
        self.assertIn('UID', job['message'])
        self.assertEqual(self.respond(job_id, True)[0], 400)
        self.no_evidence()

    def test_legacy_client_cannot_skip_family_review_or_bind_special_image(self):
        file = upload('first.png', 'blue')
        def pending(*args, **kwargs):
            return {**self.read(*args, **kwargs), 'confirmFamily': '卡头待核对'}
        self.analyze.side_effect = pending
        job_id, job = self.start([file])
        self.assertEqual(job['status'], 'review')
        self.assertEqual(job['preview'][0]['warning'], '卡头待核对')
        self.respond(job_id, False)
        self.no_evidence()
        self.analyze.side_effect = lambda *a, **k: self.read(*a, **k, slot='standard')
        self.assertEqual(self.start([file])[1]['status'], 'error')
        self.no_evidence()
        self.analyze.side_effect = lambda *a, **k: {
            'kind': 'unsupported', 'source_sha256': 'a'*64, 'confirmFamily': '这张图可能是新手池'}
        self.assertIn('新手池', self.start([file])[1]['message'])
        self.no_evidence()

    def test_recognition_and_commit_failures_discard_staged_files(self):
        self.analyze.side_effect = ValueError('识别失败')
        self.assertEqual(self.start()[1]['status'], 'error')
        self.no_evidence()
        self.analyze.side_effect = self.read
        job_id, _ = self.start()
        with patch('server.save_json', side_effect=OSError('写入失败')):
            self.assertEqual(self.respond(job_id, True)[0], 400)
        self.score.assert_called_once()
        self.score.reset_mock()
        self.no_evidence()


if __name__ == '__main__':
    unittest.main()
