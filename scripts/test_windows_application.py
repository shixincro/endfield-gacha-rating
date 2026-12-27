"""Exercise the portable application's source allowlist without building a release."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from build_windows_release import APPLICATION_FILES, ROOT, copy


class PackagedApplicationTests(unittest.TestCase):
    def test_isolated_five_pool_import(self):
        # Only the declared portable source tree may satisfy imports. Use
        # installed Python and Node rather than copying bundled runtimes.
        with tempfile.TemporaryDirectory(prefix='rating-portable-') as scratch:
            tools = Path(scratch) / 'tools'
            for folder, names in APPLICATION_FILES.items():
                for name in names:
                    relative = Path(folder) / name
                    self.assertFalse(relative.is_absolute())
                    self.assertTrue({'data', '..', 'test_outputs'}.isdisjoint(relative.parts))
                    copy(ROOT / 'tools' / relative, tools / relative)
            self.assertTrue((tools / 'character_abc_score/four_six.js').is_file())
            app = tools / 'gacha_rating_app'
            rows = []
            for name, n, hit in [('熔火灼痕', 10, '莱万汀'), ('绚丽异彩', 12, '伊冯'),
                                 ('辉光庆典', 12, '洁尔佩塔'), ('基础寻访', 3, None),
                                 ('启程寻访', 40, '艾尔黛拉')]:
                for _ in range(n):
                    seq = str(len(rows) + 1)
                    rows.append(dict(seqId=seq, gachaTs=seq, poolId=name, poolName=name,
                                     charName='四星角色', rarity=4, isFree=False))
                if hit:
                    rows[-1].update(charName=hit, rarity=6)
            source = {'code': 0, 'data': {'list': rows[::-1], 'hasMore': False}}
            command = """
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
import server, special_screenshot
record = server.import_text_record({'name':'synthetic.json', 'text':sys.stdin.read()})
saved = json.loads((server.DATA / record['id'] / 'session.json').read_text(encoding='utf8'))
print(json.dumps(saved['result']))
"""
            run = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', command],
                                 input=json.dumps(source), encoding='utf8', cwd=app,
                                 capture_output=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            result = json.loads(run.stdout)
            self.assertEqual(result['character']['version'], 'character-four-v8-joint-six-mean-v1')
            self.assertEqual(set(result['character']['specialPools']),
                             {'reprint', 'celebration', 'standard', 'beginner'})
            for axis, metric in [('characterSix', 'six'), ('up', 'up'), ('limited', 'catalog')]:
                comparison = result['axes'][axis]['details']['comparison']
                self.assertEqual(comparison['metric'], metric)
                self.assertAlmostEqual(comparison['delta'], comparison['expected'] - comparison['actual'])
            six = result['axes']['characterSix']['details']['comparison']
            self.assertEqual((six['fixed'], six['six']), (43, 4))
            self.assertNotIn('comparison', result['character']['fourScores']['views']['mixed']['limited']['details'])


if __name__ == '__main__':
    unittest.main()
