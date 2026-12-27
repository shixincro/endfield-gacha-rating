"""Portable test entry point. Tests create only synthetic temporary records."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(args, cwd=ROOT):
    print('Running: ' + ' '.join(map(str, args)), flush=True)
    subprocess.run(args, cwd=cwd, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ocr', action='store_true', help='Also run OCR tests (avatar assets required).')
    parser.add_argument('--browser-url', help='Also test a built static browser site (Playwright and a browser required).')
    parser.add_argument('--five-pool-fixtures', type=Path,
                        help='Run the five-pool UI test on a loopback --browser-url with five synthetic PNGs.')
    args = parser.parse_args()
    if args.five_pool_fixtures:
        if not re.fullmatch(r'http://127\.0\.0\.1:\d+/', args.browser_url or ''):
            parser.error('--five-pool-fixtures requires --browser-url http://127.0.0.1:PORT/')
        for family in ('debut', 'reprint', 'celebration', 'standard', 'beginner'):
            image = args.five_pool_fixtures / (family + '.png')
            if not image.is_file():
                parser.error('Missing synthetic screenshot: ' + str(image))
    node = shutil.which('node')
    if not node:
        raise SystemExit('Node.js is required.')
    app = ROOT/'tools/gacha_rating_app'
    (app/'test_outputs').mkdir(exist_ok=True)
    run([sys.executable,'-X','utf8','-m','unittest','discover','-s','tools/gacha_rating_app','-p','test_*.py'])
    js_tests = sorted(app.glob('test_*.js')) + sorted((ROOT/'tools/character_five_score').glob('test_*.js'))
    scoring = ROOT/'tools/character_abc_score'
    for pattern in ('four*.test.js', '*_joint.test.js', 'special_pools.test.js', 'flat*.test.js'):
        js_tests.extend(sorted(scoring.glob(pattern)))
    run([node,'--test',*map(str,js_tests)])
    run([sys.executable,'-X','utf8','-m','unittest','discover','-s','tools/weapon_score_v2','-p','test_*.py'])
    run([sys.executable,'-X','utf8','-m','unittest','discover','-s','scripts','-p','test_*.py'])
    run([sys.executable,'-X','utf8','browser/tests/python_bridge_test.py'])
    run([node,'--test','browser/tests/weapon.test.mjs'])
    run([node,'--test','browser/tests/api-dispatch.test.cjs'])
    if args.ocr:
        run([sys.executable,'-X','utf8','scripts/check_environment.py'])
        run([sys.executable,'-X','utf8','-m','unittest','discover','-s','tools/gacha_ocr_prototype','-p','test_*.py'])
    if args.browser_url:
        run([node,'browser/tests/browser-integration.cjs',args.browser_url])
        if args.five_pool_fixtures:
            run([node,'browser/tests/five-pool-ui.cjs',args.browser_url,str(args.five_pool_fixtures.resolve())])


if __name__ == '__main__':
    main()
