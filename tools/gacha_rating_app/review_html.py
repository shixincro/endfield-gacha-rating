#!/usr/bin/env python3
"""Render a deterministic offline review page from a gacha-rating session JSON.

The input is the file exported by “保存记录JSON” (``gacha-rating-session-v1``).
Every number is read from the session ledger/result or derived with fixed
arithmetic; there is no network, model, random source or current-time call.
Running the script twice on the same file produces byte-identical HTML.

Usage:
    python tools/gacha_rating_app/review_html.py 抽卡评分记录.json --out review.html
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSION = 'review-html-v1'
CST = timezone(timedelta(hours=8))
AXES = (
    ('characterSix', '六星角色'),
    ('up', 'UP'),
    ('limited', '限定'),
    ('five', '五星'),
    ('weaponSix', '武器六星'),
    ('signature', '专武'),
)
CSS = r"""  :root{
    --bg:#0d0f13;
    --bg2:#151920;
    --bg3:#1b2029;
    --ink:#e9ecf2;
    --muted:#9aa3b2;
    --rule:#262c38;
    --accent:#f2b134;
    --accent2:#4fd1c5;
    --loss:#e2604a;
    --good:#69d29a;
    --radius:16px;
    --max:1060px;
    --mono:ui-monospace,"SFMono-Regular","Cascadia Mono","Consolas","Liberation Mono",monospace;
    --sans:"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans SC",system-ui,-apple-system,"Segoe UI",sans-serif;
  }

  *{box-sizing:border-box}
  html{scroll-behavior:smooth}
  body{
    margin:0;
    font-family:var(--sans);
    font-size:16px;
    line-height:1.75;
    color:var(--ink);
    background:
      radial-gradient(1100px 560px at 12% -12%, rgba(242,177,52,.10), transparent 62%),
      radial-gradient(900px 520px at 102% 6%, rgba(79,209,197,.085), transparent 58%),
      var(--bg);
    -webkit-font-smoothing:antialiased;
  }
  ::selection{background:rgba(242,177,52,.28)}

  a{color:var(--accent2);text-decoration:none}
  a:hover{text-decoration:underline}

  .page{max-width:var(--max);margin:0 auto;padding:0 24px 80px}

  /* ---------- hero ---------- */
  .hero{padding:72px 0 44px}
  .kicker{
    font-family:var(--mono);font-size:11px;letter-spacing:.22em;
    text-transform:uppercase;color:var(--muted);
    display:flex;flex-wrap:wrap;gap:14px;align-items:center;
  }
  .kicker .uid{margin-left:auto;color:var(--accent)}
  .hero h1{
    margin:18px 0 14px;
    font-size:clamp(38px,6.4vw,68px);
    line-height:1.06;
    letter-spacing:-.03em;
    font-weight:800;
  }
  .hero h1 span{color:var(--accent)}
  .hero .sub{color:var(--muted);font-size:clamp(15px,2vw,18px);margin:0;max-width:62ch}

  .verdict{
    margin:28px 0 0;display:flex;flex-wrap:wrap;gap:14px 22px;align-items:center;
    border:1px solid var(--rule);border-left:3px solid var(--accent);
    background:linear-gradient(90deg, rgba(242,177,52,.10), rgba(242,177,52,.02));
    border-radius:0 12px 12px 0;padding:16px 20px;
  }
  .verdict .big{font-family:var(--mono);font-size:22px;font-weight:700;color:var(--accent);letter-spacing:-.01em}
  .verdict .txt{color:var(--muted);font-size:14.5px}
  .verdict .pill{
    font-family:var(--mono);font-size:12px;color:var(--accent);
    border:1px solid rgba(242,177,52,.45);background:rgba(242,177,52,.08);
    padding:3px 10px;border-radius:99px;white-space:nowrap;
  }

  .stats{
    display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:18px;
  }
  .stat{
    background:linear-gradient(180deg, rgba(255,255,255,.045), rgba(255,255,255,.014));
    border:1px solid var(--rule);border-radius:14px;padding:18px 18px 16px;
  }
  .stat .num{
    font-family:var(--mono);font-size:30px;font-weight:700;line-height:1.1;
    color:var(--accent);letter-spacing:-.02em;
  }
  .stat .num small{font-size:13px;color:var(--muted);font-weight:400;letter-spacing:0}
  .stat .lbl{font-size:12px;color:var(--muted);letter-spacing:.04em;margin-top:6px}
  .stat.alt .num{color:var(--accent2)}
  .stat.bad .num{color:var(--loss)}

  /* ---------- toc ---------- */
  .toc{
    display:flex;flex-wrap:wrap;gap:8px;padding:14px 0;
    border-top:1px solid var(--rule);border-bottom:1px solid var(--rule);
    margin-bottom:8px;
  }
  .toc a{
    font-size:12.5px;color:var(--muted);border:1px solid var(--rule);
    border-radius:99px;padding:4px 11px;text-decoration:none;
    transition:border-color .15s,color .15s,background .15s;
  }
  .toc a:hover{color:var(--ink);border-color:var(--muted);background:rgba(255,255,255,.04)}

  /* ---------- sections ---------- */
  section{padding:64px 0;border-bottom:1px solid var(--rule)}
  .sec-head{display:flex;align-items:baseline;gap:16px;margin-bottom:6px}
  .sec-num{font-family:var(--mono);font-size:12px;letter-spacing:.2em;color:var(--accent);flex:0 0 auto}
  h2{margin:0;font-size:clamp(25px,3.3vw,35px);line-height:1.2;letter-spacing:-.02em}
  .lede{color:var(--muted);max-width:74ch;margin:10px 0 28px;font-size:15px}
  h3{font-size:17px;margin:0 0 8px;letter-spacing:-.01em}
  h4{font-size:14px;margin:0 0 6px;color:var(--ink);letter-spacing:.01em}
  p{margin:0 0 14px}
  .muted{color:var(--muted)}

  .grid-2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
  .grid-3{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}

  .card{
    background:var(--bg2);border:1px solid var(--rule);border-radius:var(--radius);
    padding:22px;
  }
  .card .tag{
    display:inline-block;font-family:var(--mono);font-size:10.5px;letter-spacing:.14em;
    color:var(--muted);border:1px solid var(--rule);border-radius:99px;
    padding:2px 8px;margin-bottom:12px;
  }
  .card h3{font-size:16.5px}
  .card p{font-size:14.5px;color:var(--muted);margin:0}
  .card strong{color:var(--ink);font-weight:600}

  .callout{
    border-left:3px solid var(--accent);border-radius:0 10px 10px 0;
    background:rgba(242,177,52,.06);padding:16px 18px;margin:22px 0;
    font-size:14.5px;color:var(--ink);
  }
  .callout .k{color:var(--accent);font-weight:700}
  .callout.loss{border-color:var(--loss);background:rgba(226,96,74,.06)}
  .callout.loss .k{color:var(--loss)}
  .callout.good{border-color:var(--accent2);background:rgba(79,209,197,.06)}
  .callout.good .k{color:var(--accent2)}
  .callout p:last-child{margin-bottom:0}

  /* ---------- table ---------- */
  .table-wrap{
    overflow:auto;max-height:620px;border:1px solid var(--rule);border-radius:14px;
    background:var(--bg2);
  }
  table{width:100%;border-collapse:collapse;min-width:880px;font-size:13.5px}
  thead th{
    position:sticky;top:0;z-index:1;background:#11151c;text-align:left;
    padding:12px 14px;font-size:11.5px;letter-spacing:.08em;font-weight:600;
    color:var(--muted);border-bottom:1px solid var(--rule);white-space:nowrap;
  }
  tbody td{padding:12px 14px;border-bottom:1px solid rgba(255,255,255,.05);vertical-align:top}
  tbody tr:last-child td{border-bottom:none}
  tbody tr:hover{background:rgba(255,255,255,.028)}
  .num{font-family:var(--mono);font-variant-numeric:tabular-nums;white-space:nowrap}
  .cell-name{font-weight:600;white-space:nowrap}
  .cell-sub{display:block;font-size:11.5px;color:var(--muted);font-weight:400;margin-top:2px}
  .loss-cell{color:var(--loss);font-weight:600}
  .zero{color:var(--muted)}

  .badge{
    display:inline-block;font-size:10.5px;line-height:1.6;padding:1px 7px;
    border-radius:99px;border:1px solid;margin:0 2px;white-space:nowrap;
    font-family:var(--mono);letter-spacing:.02em;
  }
  .badge.off{color:var(--loss);border-color:rgba(226,96,74,.42);background:rgba(226,96,74,.08)}
  .badge.up{color:var(--accent2);border-color:rgba(79,209,197,.42);background:rgba(79,209,197,.08)}
  .badge.guar{color:var(--accent);border-color:rgba(242,177,52,.42);background:rgba(242,177,52,.08)}

  .note{font-size:12.5px;color:var(--muted);margin-top:12px;line-height:1.7}
  .note strong{color:var(--ink);font-weight:600}

  /* ---------- charts ---------- */
  .chart-grid{display:grid;grid-template-columns:1fr;gap:14px;align-items:stretch}
  .chart-card{
    background:var(--bg2);border:1px solid var(--rule);border-radius:var(--radius);
    padding:20px 20px 18px;margin:0;
  }
  .chart-card figcaption{
    font-size:12.5px;color:var(--muted);margin-bottom:16px;letter-spacing:.02em;
  }
  .chart-card figcaption b{color:var(--ink);font-weight:600;display:block;font-size:13.5px;margin-bottom:2px}

  .bars{display:grid;gap:11px}
  .bar-row{display:grid;grid-template-columns:132px minmax(0,1fr) 78px;align-items:center;gap:12px}
  .bar-name{font-size:12.5px;color:var(--ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .bar-track{
    position:relative;height:14px;border-radius:4px;overflow:hidden;
    background:rgba(255,255,255,.05);
  }
  .bar-fill{height:100%;border-radius:4px;background:linear-gradient(90deg, rgba(79,209,197,.55), var(--accent2))}
  .bar-fill.hot{background:linear-gradient(90deg, rgba(242,177,52,.55), var(--accent))}
  .bar-fill.bad{background:linear-gradient(90deg, rgba(226,96,74,.45), var(--loss))}
  .bar-fill.dim{background:rgba(154,163,178,.32)}
  .bar-val{font-family:var(--mono);font-size:12px;color:var(--muted);text-align:right;font-variant-numeric:tabular-nums}
  .bar-val b{color:var(--ink);font-weight:600}

  .bar-track.ref::after{
    content:"";position:absolute;top:0;bottom:0;left:50%;width:1px;
    background:rgba(255,255,255,.28);
  }
  .bar-track.avg::after{
    content:"";position:absolute;top:-3px;bottom:-3px;left:58.75%;width:1px;
    background:rgba(242,177,52,.55);
  }

  .svg-wrap{width:100%}
  .svg-wrap svg{width:100%;height:auto;display:block;overflow:visible}
  .svg-wrap .gridline{stroke:var(--rule);stroke-width:1;stroke-dasharray:2 4}
  .svg-wrap .axis-label{fill:var(--muted);font-size:9px;font-family:var(--mono)}
  .svg-wrap .trail{fill:none;stroke:var(--accent2);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
  .svg-wrap .trail-area{fill:rgba(79,209,197,.10)}
  .svg-wrap .dot{fill:var(--accent2)}
  .svg-wrap .dot-hot{fill:var(--accent)}
  .svg-wrap .dot-end{fill:var(--loss)}
  .svg-wrap .lbl{fill:var(--ink);font-size:10px;font-family:var(--mono)}
  .svg-wrap .lbl-hot{fill:var(--accent);font-size:11px;font-family:var(--mono);font-weight:700}
  .svg-wrap .lbl-end{fill:var(--loss);font-size:11px;font-family:var(--mono);font-weight:700}
  .svg-wrap .xl{fill:var(--muted);font-size:9.5px}

  .legend{display:flex;flex-wrap:wrap;gap:16px;font-size:11.5px;color:var(--muted);margin-top:14px}
  .legend i{display:inline-block;width:18px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}

  /* ---------- rules ---------- */
  .principles{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:26px}
  .principle{
    border:1px solid var(--rule);border-radius:14px;padding:18px;
    background:linear-gradient(180deg, rgba(255,255,255,.04), rgba(255,255,255,.012));
  }
  .principle .n{font-family:var(--mono);font-size:11px;color:var(--accent);letter-spacing:.16em}
  .principle h3{font-size:15.5px;margin:8px 0 6px}
  .principle p{font-size:13.5px;color:var(--muted);margin:0}

  .rules{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:6px}
  .rule{
    border:1px solid var(--rule);border-radius:14px;padding:18px 20px;background:var(--bg2);
    position:relative;
  }
  .rule .rn{
    font-family:var(--mono);font-size:11px;letter-spacing:.14em;color:var(--accent);
  }
  .rule h3{font-size:15.5px;margin:6px 0 8px}
  .rule p{font-size:13.5px;color:var(--muted);margin:0 0 10px}
  .rule .do{
    font-size:13px;color:var(--ink);border-top:1px dashed var(--rule);padding-top:10px;
  }
  .rule .do .k{color:var(--accent2);font-weight:600}
  .rule .why{font-size:12.5px;color:var(--loss);margin-top:8px}

  .template{
    background:#090b0e;border:1px solid var(--rule);border-radius:12px;
    padding:20px 22px;font-family:var(--mono);font-size:12.8px;line-height:2;
    color:var(--muted);white-space:pre-wrap;overflow-wrap:anywhere;
  }
  .template b{color:var(--accent);font-weight:600}

  .checklist{display:grid;gap:0;border-top:1px solid var(--rule);margin-top:4px}
  .check{display:flex;gap:12px;align-items:flex-start;padding:12px 2px;border-bottom:1px solid var(--rule)}
  .check .box{
    flex:0 0 auto;width:16px;height:16px;margin-top:5px;border-radius:4px;
    border:1px solid var(--muted);
  }
  .check .t{font-size:14px}
  .check .t small{display:block;color:var(--muted);font-size:12.5px;margin-top:2px}

  /* ---------- misc ---------- */
  .split{display:grid;grid-template-columns:1.35fr .65fr;gap:14px;align-items:start}
  .kv{display:grid;gap:10px}
  .kv div{display:flex;justify-content:space-between;gap:12px;font-size:13.5px;border-bottom:1px dashed var(--rule);padding-bottom:8px}
  .kv span:first-child{color:var(--muted)}
  .kv span:last-child{font-family:var(--mono);color:var(--ink);text-align:right}

  footer{padding:44px 0 0;color:var(--muted);font-size:12.5px}
  footer .line{display:flex;flex-wrap:wrap;gap:8px 18px;justify-content:space-between;border-top:1px solid var(--rule);padding-top:18px}

  @media (max-width:900px){
    .stats{grid-template-columns:1fr 1fr}
    .grid-3,.grid-2,.principles,.rules{grid-template-columns:1fr}
    .chart-grid,.split{grid-template-columns:1fr}
    .hero{padding-top:52px}
    section{padding:48px 0}
  }
  @media (max-width:560px){
    .page{padding:0 16px 56px}
    .stats{grid-template-columns:1fr}
    .bar-row{grid-template-columns:96px minmax(0,1fr) 64px;gap:9px}
    .bar-name{font-size:12px}
    .verdict .big{font-size:19px}
    .table-wrap{overflow:visible;max-height:none;border:0;border-radius:0}
    .table-wrap table,.table-wrap tbody{display:block;width:100%;min-width:0!important}
    .table-wrap table{font-size:13px}
    .table-wrap thead{display:none}
    .table-wrap tbody tr{display:block;width:100%;border:1px solid var(--rule);border-radius:12px;margin-bottom:10px;padding:8px 12px;background:rgba(255,255,255,.02)}
    .table-wrap td{display:flex;align-items:flex-start;gap:10px;border:0;padding:5px 0;white-space:normal;text-align:right;overflow-wrap:anywhere}
    .table-wrap td::before{content:attr(data-label);color:var(--muted);font-weight:600;text-align:left;white-space:nowrap;flex:0 0 76px}
    .table-wrap td .cell-value{flex:1;min-width:0}
    .table-wrap td.cell-name{font-weight:700}
  }

  @media print{
    body{background:#fff;color:#111}
    .toc{display:none}
    .page{max-width:none;padding:0}
    section{page-break-inside:avoid}
    .card,.chart-card,.rule,.principle,.table-wrap{break-inside:avoid}
  }"""


def esc(value):
    return html.escape(str(value), quote=True)


def f2(value):
    return f'{value:.2f}'


def f1(value):
    return f'{value:.1f}'


def pct(value, digits=1):
    return f'{value * 100:.{digits}f}%'


def mean(values):
    return sum(values) / len(values) if values else 0.0


def compact(value):
    text = f'{value:.2f}'.rstrip('0').rstrip('.')
    return text or '0'


def cn_number(value):
    return {0: '零', 1: '一', 2: '两', 3: '三', 4: '四', 5: '五',
            6: '六', 7: '七', 8: '八', 9: '九', 10: '十'}.get(value, str(value))


def short_name(name):
    base = str(name).split('、')[0].strip()
    return base[:2] if len(base) > 2 else base


def date_text(timestamp):
    return datetime.fromtimestamp(timestamp, CST).strftime('%Y-%m-%d')


def time_text(timestamp):
    return datetime.fromtimestamp(timestamp, CST).strftime('%Y-%m-%d %H:%M:%S')


def quality_state(score):
    if score >= 70:
        return '偏欧'
    if score >= 55:
        return '偏好'
    if score >= 45:
        return '中位'
    if score >= 30:
        return '偏弱'
    return '偏非'


def weapon_state(score):
    if score >= 45:
        return '中位'
    if score >= 30:
        return '略非'
    if score >= 10:
        return '偏非'
    return '极非'


def quality_rank_state(score):
    if score >= 70:
        return '偏欧'
    if score >= 55:
        return '偏好'
    if score >= 45:
        return '中位'
    if score >= 10:
        return '偏非'
    return '垫底'


def quantity_state(score):
    if 45 <= score <= 55:
        return '正常'
    if score >= 70:
        return '偏欧'
    if score >= 55:
        return '偏好'
    if score >= 30:
        return '偏非'
    return '垫底'


def as_float(value, default=0.0):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default


class Entry:
    def __init__(self, character, pulls, water, off, limited_off, forced, kind):
        self.character = character
        self.pulls = pulls
        self.water = water
        self.off = off
        self.limited_off = limited_off
        self.forced = forced
        self.kind = kind


class Pool:
    def __init__(self, raw, row, first):
        self.raw = raw
        self.row = row or {}
        self.banner = raw.get('banner', '')
        self.up = raw.get('up', '')
        self.index = int(raw.get('index') or 0)
        self.total = int(raw.get('total') or 0)
        self.tail = int(raw.get('tail') or 0)
        self.initial = int(raw.get('initialPity') or 0)
        self.first = first
        self.entries = []
        previous_at = 0
        for position, event in enumerate(sorted(raw.get('events') or [], key=lambda item: item.get('at', 0))):
            at = int(event.get('at', 0))
            pulls = at - previous_at if position else at
            water = self.initial + at if position == 0 else pulls
            raw_text = str((event.get('evidence') or {}).get('raw') or '')
            self.entries.append(Entry(
                event.get('character', ''),
                pulls,
                water,
                event.get('character') != self.up,
                '歪限定' in raw_text,
                bool(event.get('forced')),
                'main',
            ))
            previous_at = at
        for event in raw.get('rush') or []:
            evidence = event.get('evidence') or {}
            self.entries.append(Entry(
                event.get('character', ''),
                int(evidence.get('interval') or 0),
                None,
                event.get('character') != self.up,
                '歪限定' in str(evidence.get('raw') or ''),
                False,
                'rush',
            ))
        self.main_entries = [entry for entry in self.entries if entry.kind == 'main']
        self.rush_entries = [entry for entry in self.entries if entry.kind == 'rush']
        self.loss = as_float(self.row.get('localLoss'))
        self.counted_loss = as_float(self.row.get('countedLoss'), self.loss)
        self.ideal = self.row.get('idealStop')
        actual = self.row.get('actual') or {}
        self.actual_stop = int(actual.get('stop') or self.total)
        self.permanent = int(actual.get('permanent') or 0)
        self.missed_free = int(self.row.get('missedFree', 0) or 0)
        self.has_up = any(entry.character == self.up for entry in self.main_entries)
        self.off_entries = [entry for entry in self.main_entries if entry.off]

    @property
    def stop_delta(self):
        return self.actual_stop - int(self.ideal) if isinstance(self.ideal, (int, float)) else None

    @property
    def rush_interval(self):
        return self.rush_entries[0].pulls if self.rush_entries else 0


class Review:
    def __init__(self, session, source_name):
        self.session = session
        self.source_name = source_name
        self.ledger = session.get('ledger') or {}
        self.result = session.get('result') or {}
        self.planning = self.result.get('planning') or {}
        self.summary = self.planning.get('summary') or {}
        self.character = self.result.get('character') or {}
        self.counts = self.character.get('counts') or {}
        self.effective = self.character.get('effectiveCounts') or {}
        self.weapon = self.result.get('weapon') or {}
        self.axes = self.result.get('axes') or {}
        rows = {row.get('index'): row for row in self.planning.get('pools') or []}
        raw_pools = sorted(self.ledger.get('character', {}).get('pools') or [],
                           key=lambda item: item.get('index', 0))
        self.pools = [Pool(raw, rows.get(raw.get('index')), position == 0)
                      for position, raw in enumerate(raw_pools)]
        self.main_draws = int(self.counts.get('main') or sum(pool.total for pool in self.pools))
        self.rush_count = int(self.counts.get('rush') or 0)
        self.total_draws = int(self.counts.get('total') or self.main_draws + self.rush_count * 10)
        self.main_six = int(self.effective.get('mainSix') or sum(len(pool.main_entries) for pool in self.pools))
        self.main_up = int(self.effective.get('mainUp') or sum(1 for pool in self.pools
                                                               for entry in pool.main_entries
                                                               if not entry.off))
        self.main_limited = int(self.effective.get('mainLimitedWeight') or 0)
        self.limited_off = sum(1 for pool in self.pools for entry in pool.main_entries if entry.limited_off)
        self.six_waters = [entry.water for pool in self.pools for entry in pool.main_entries if entry.water]
        self.avg_six = mean(self.six_waters)
        self.rate_six = self.main_six / self.main_draws if self.main_draws else 0.0
        self.loss = as_float(self.summary.get('localLossSignedSum'),
                             sum(pool.loss for pool in self.pools))
        self.opportunity = as_float((self.summary.get('opportunity') or {}).get('total'))
        actual_loss = self.planning.get('actualLoss') or {}
        self.observed_loss = as_float(actual_loss.get('total'))
        self.standard = as_float(actual_loss.get('standardValue'), 15)
        self.tier = self.summary.get('lossTier')
        self.tier_title = self.summary.get('title') or ''
        self.tier_text = f'{self.tier} / 5' if self.tier is not None else '—'
        self.tier_label = f'第 {self.tier} / 5 档' if self.tier is not None else '档位未计算'
        self.top_pool = max(self.pools, key=lambda pool: pool.loss, default=None)
        self.top_share = self.loss and (self.top_pool.loss / self.loss if self.top_pool else 0.0) or 0.0
        self.zero_pools = [pool for pool in self.pools if not pool.entries]
        self.zero_draws = sum(pool.total for pool in self.zero_pools)
        self.big_pools = [pool for pool in self.pools if pool.total >= 100]
        self.peak_pool = max(self.pools, key=lambda pool: pool.initial, default=None)
        self.forced_entries = [entry for pool in self.pools for entry in pool.main_entries if entry.forced]
        self.forced_pool = next((pool for pool in self.pools
                                 if any(entry.forced for entry in pool.main_entries)), None)
        self.missed_free_pool = next((pool for pool in self.pools if pool.missed_free > 0), None)
        self.up_pools = [pool for pool in self.pools if pool.has_up]
        self.up_loss_pools = [pool for pool in self.pools if pool.has_up and pool.loss > 0.005]
        self.identity = (self.ledger.get('identity') or {})
        documents = session.get('documents') or []
        first_document = documents[0] if documents else {}
        self.uid = self.identity.get('uid') or (first_document.get('identity') or {}).get('uid') or '—'
        self.nickname = (first_document.get('identity') or {}).get('name') or ''
        self.source_image = first_document.get('file') or ''
        if self.source_image.startswith('Screenshot_') and len(self.source_image) > 30:
            self.source_image = self.source_image[:30]
        overview_rows = ((first_document.get('overview') or {}).get('character') or {}).get('evidence', {}).get('rows', [])
        overview_texts = [str(row.get('text', '')) for row in overview_rows]
        self.screenshot_up_average = None
        if 'UP平均' in overview_texts:
            index = overview_texts.index('UP平均')
            if index > 0:
                try:
                    self.screenshot_up_average = float(overview_texts[index - 1])
                except ValueError:
                    self.screenshot_up_average = None
        self.updated = session.get('updatedAt')
        self.date = date_text(self.updated) if isinstance(self.updated, (int, float)) else ''
        self.six_score = as_float((self.axes.get('characterSix') or {}).get('score'))
        self.up_score = as_float((self.axes.get('up') or {}).get('score'))
        self.limited_score = as_float((self.axes.get('limited') or {}).get('score'))
        self.quality_score = min(self.up_score, self.limited_score)
        self.quality = quality_state(self.quality_score)
        self.quantity = quantity_state(self.six_score)
        self.quantity_axis = quality_state(self.six_score)
        self.quality_rank = quality_rank_state(self.quality_score)

    # ------------------------------------------------------------------ parts
    def stat_cards(self):
        top = self.top_pool
        top_text = (f'期望亏损 <strong>{f2(self.loss)} 抽</strong>，其中{esc(short_name(top.banner))}一池 '
                    f'<strong>{f2(top.loss)}</strong>（{pct(self.top_share)}），'
                    f'直接把记录送进第 {self.tier} 档「{esc(self.tier_title)}」。'
                    if top and self.tier else
                    f'期望亏损 <strong>{f2(self.loss)} 抽</strong>。')
        return f'''<div class="grid-3">
        <div class="card">
          <span class="tag">QUANTITY</span>
          <h3>出金数量 · {esc(self.quantity_axis)}</h3>
          <p>{self.main_draws} 抽 {self.main_six} 个六星，平均 <strong>{compact(self.avg_six)} 抽 / 金</strong>；六星数量轴 <strong>{f1(self.six_score)}</strong> 分，约第 {round(self.six_score)} 百分位，属于{esc(self.quantity)}范围。</p>
        </div>
        <div class="card">
          <span class="tag">QUALITY</span>
          <h3>出 UP 质量 · {esc(self.quality)}</h3>
          <p>{self.main_six} 个六星里 <strong>{self.main_six - self.main_up} 个歪</strong>（{pct((self.main_six - self.main_up) / self.main_six if self.main_six else 0)}），只有 {self.main_up} 个 UP；UP 轴 <strong>{f1(self.up_score)}</strong>、限定轴 <strong>{f1(self.limited_score)}</strong>，约第 {round(self.up_score)}–{round(self.limited_score)} 百分位。</p>
        </div>
        <div class="card">
          <span class="tag">STOPPING</span>
          <h3>停点成本 · {'最贵' if self.top_share >= 0.5 else '可控'}</h3>
          <p>{top_text}</p>
        </div>
      </div>'''

    def conclusion_callout(self):
        top = self.top_pool
        if not top:
            return ''
        entering = top.initial
        first_off = next((entry for entry in top.off_entries), None)
        if first_off:
            detail = (f'{esc(short_name(top.banner))}是带着 {entering} 水位进场的。{first_off.pulls} 抽出'
                      f'{esc(first_off.character)}（歪），水位被兑现并清零；随后又继续到 {top.total} 抽，'
                      f'留下 {top.tail} 水位。')
        else:
            detail = (f'{esc(short_name(top.banner))}带着 {entering} 水位进场，最终停在 {top.total} 抽，'
                      f'留下 {top.tail} 水位。')
        return f'''<div class="callout">
        <p><span class="k">最关键的一句：</span>这次不是“抽不起”，是“停不住”。{cn_number(len(self.zero_pools))}池一点点垫出的 {entering} 水位，在{esc(short_name(top.banner))}被一次{'歪' if first_off else '出金'}清空——那一池就贡献了全部期望亏损的 {pct(self.top_share)}。</p>
      </div>'''

    def pool_rows(self):
        rows = []
        for pool in self.pools:
            six_lines = []
            for position, entry in enumerate(pool.main_entries):
                badge = ''
                if entry.forced:
                    badge = ' <span class="badge guar">120 保底</span>'
                elif entry.off:
                    badge = (' <span class="badge off">歪·限定</span>' if entry.limited_off
                             else ' <span class="badge off">歪</span>')
                else:
                    badge = ' <span class="badge up">UP</span>'
                water = f'/{entry.water}' if position == 0 and pool.initial else ''
                six_lines.append(f'{esc(entry.character)} {entry.pulls}{water}{badge}')
            for entry in pool.rush_entries:
                six_lines.append(f'{esc(entry.character)} {entry.pulls} <span class="badge off">rush</span>')
            six_cell = '<br>'.join(six_lines) if six_lines else '<span class="muted">—</span>'
            rush_note = (f' <span class="muted">(+{pool.rush_interval} rush)</span>'
                         if pool.rush_entries else '')
            if isinstance(pool.ideal, (int, float)) and pool.stop_delta is not None:
                delta = pool.stop_delta
                sign = '0' if delta == 0 else (f'+{delta}' if delta > 0 else f'−{abs(delta)}')
                stop = f'{int(pool.ideal)} <span class="muted">({sign})</span>'
            else:
                stop = '—'
            loss = (f'<td class="num loss-cell" data-label="期望亏损"><span class="cell-value">{f2(pool.loss)}</span></td>' if pool.loss > 0.005
                    else '<td class="num zero" data-label="期望亏损"><span class="cell-value">0</span></td>')
            rows.append(f'''            <tr>
              <td class="num" data-label="序号"><span class="cell-value">{pool.index}</span></td>
              <td class="cell-name" data-label="卡池"><span class="cell-value">{esc(pool.banner)}{'<span class="cell-sub">首池</span>' if pool.first else ''}</span></td>
              <td class="num" data-label="抽数"><span class="cell-value">{pool.total}{rush_note}</span></td>
              <td data-label="六星出货"><span class="cell-value">{six_cell}</span></td>
              <td data-label="UP"><span class="cell-value">{esc(pool.up)}</span></td>
              <td class="num" data-label="池末水位"><span class="cell-value">{pool.tail}</span></td>
              <td class="num" data-label="参考停点"><span class="cell-value">{stop}</span></td>
              {loss}
            </tr>''')
        return '\n'.join(rows)

    def draw_bars(self):
        largest = max((pool.total for pool in self.pools), default=1) or 1
        rows = []
        for pool in self.pools:
            width = pool.total / largest * 100
            if pool is self.top_pool and pool.loss > 0:
                klass = 'hot'
            elif pool.total >= 100:
                klass = ''
            else:
                klass = 'dim'
            rows.append(f'''            <div class="bar-row">
              <span class="bar-name">{esc(pool.banner)}</span>
              <div class="bar-track"><div class="bar-fill {klass}" style="width:{width:.1f}%"></div></div>
              <span class="bar-val"><b>{pool.total}</b> · 尾{pool.tail}</span>
            </div>''')
        return '\n'.join(rows)

    def trail_svg(self):
        tails = [0] + [pool.tail for pool in self.pools]
        top = max(40, max(tails))
        scale = 2.6 if top <= 45 else 120 / top
        xs = [20 + (600 * index / max(1, len(tails) - 1)) for index in range(len(tails))]
        ys = [140 - value * scale for value in tails]
        grid_values = [0, 20, 40] if top <= 45 else [0, top / 2, top]
        grid = '\n'.join(
            f'              <line class="gridline" x1="20" y1="{140 - value * scale:.1f}" x2="620" y2="{140 - value * scale:.1f}"></line>'
            f'\n              <text class="axis-label" x="0" y="{143 - value * scale:.1f}">{value:g}</text>'
            for value in grid_values)
        points = ' '.join(f'{x:.1f},{y:.1f}' for x, y in zip(xs, ys))
        area = (f'M{xs[0]:.1f},{140:.1f} ' +
                ' '.join(f'L{x:.1f},{y:.1f}' for x, y in zip(xs[1:], ys[1:])) +
                f' L{xs[-1]:.1f},150 L{xs[0]:.1f},150 Z')
        peak_index = tails.index(max(tails))
        dots = '\n'.join(
            f'              <circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="3"></circle>'
            for index, (x, y) in enumerate(zip(xs, ys)) if index < len(tails) - 1 and index != peak_index)
        labels = ''
        if 0 < peak_index < len(tails) - 1:
            labels += (f'              <circle class="dot-hot" cx="{xs[peak_index]:.1f}" cy="{ys[peak_index]:.1f}" r="5"></circle>\n'
                       f'              <text class="lbl-hot" x="{xs[peak_index]:.1f}" y="{ys[peak_index] - 11:.1f}" text-anchor="middle">{tails[peak_index]}</text>\n')
        labels += (f'              <circle class="dot-end" cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="5"></circle>\n'
                   f'              <text class="lbl-end" x="{xs[-1]:.1f}" y="{ys[-1] + 20:.1f}" text-anchor="middle">{tails[-1]}</text>')
        names = ['起'] + [pool.banner[:1] for pool in self.pools]
        xlabels = '\n'.join(
            f'              <text class="xl" x="{x:.1f}" y="166" text-anchor="middle">{esc(name)}</text>'
            for x, name in zip(xs, names))
        return f'''            <svg viewBox="0 0 640 178" role="img" aria-label="水位轨迹：{' 到 '.join(str(value) for value in tails)}">
{grid}
              <path class="trail-area" d="{area}"></path>
              <polyline class="trail" points="{points}"></polyline>
{dots}
{labels}
{xlabels}
            </svg>'''

    def six_bars(self):
        rows = []
        for pool in self.pools:
            position = 0
            for entry in pool.main_entries:
                width = entry.water / 80 * 100 + 1e-9
                klass = 'hot' if entry.forced else ('bad' if entry.off else '')
                state = '保底' if entry.forced else ('歪' if entry.off else 'UP')
                rows.append(f'''          <div class="bar-row">
            <span class="bar-name">{esc(entry.character)}</span>
            <div class="bar-track avg"><div class="bar-fill {klass}" style="width:{width:.1f}%"></div></div>
            <span class="bar-val"><b>{entry.water}</b> · {state}</span>
          </div>''')
                position += 1
        return '\n'.join(rows)

    def axis_bars(self):
        rows = []
        for key, label in AXES:
            axis = self.axes.get(key) or {}
            score = axis.get('score')
            if not isinstance(score, (int, float)):
                continue
            klass = '' if score >= 50 else 'bad'
            rows.append(f'''          <div class="bar-row">
            <span class="bar-name">{label}</span>
            <div class="bar-track ref"><div class="bar-fill {klass}" style="width:{max(0, min(100, score)):.1f}%"></div></div>
            <span class="bar-val"><b>{f1(score)}</b></span>
          </div>''')
        return '\n'.join(rows)

    def loss_bars(self):
        largest = max((pool.loss for pool in self.pools), default=0) or 1
        rows = []
        for pool in sorted(self.pools, key=lambda item: item.loss, reverse=True):
            width = pool.loss / largest * 100
            if pool is self.top_pool:
                klass = 'bad'
            elif pool.loss >= 4:
                klass = 'hot'
            else:
                klass = 'dim'
            rows.append(f'''          <div class="bar-row">
            <span class="bar-name">{esc(pool.banner)}</span>
            <div class="bar-track"><div class="bar-fill {klass}" style="width:{width:.1f}%"></div></div>
            <span class="bar-val"><b>{f2(pool.loss) if pool.loss else '0'}</b></span>
          </div>''')
        return '\n'.join(rows)

    def causes(self):
        top = self.top_pool
        groups = []
        if top and top.loss > 0 and not top.has_up:
            groups.append(('非目标/低价值池自费过深', [top]))
        after = [pool for pool in self.up_loss_pools if pool is not top]
        if after:
            groups.append(('拿到 UP 后继续抽', after))
        zero = [pool for pool in self.pools if pool.loss > 0 and not pool.has_up
                and pool is not top and pool.missed_free <= 0]
        if zero:
            groups.append(('零出货池垫水过深', zero))
        missed = [pool for pool in self.pools if pool.missed_free > 0 and pool.loss > 0]
        if missed:
            groups.append(('免费额度没用完', missed))
        return groups

    def cause_rows(self):
        rows = []
        for label, pools in self.causes():
            pools = sorted(pools, key=lambda pool: pool.loss, reverse=True)
            total = sum(round(pool.loss, 2) for pool in pools)
            rows.append(f'              <tr><td data-label="问题类型"><span class="cell-value">{label}</span></td><td data-label="涉及池"><span class="cell-value">{"、".join(esc(short_name(pool.banner)) for pool in pools)}</span></td>'
                        f'<td class="num loss-cell" data-label="合计亏损"><span class="cell-value">{f2(total)}</span></td></tr>')
        return '\n'.join(rows)

    def render(self):
        date = self.date or '—'
        title = f'终末地抽卡复盘 · {date}'
        big_pool_text = f'{cn_number(len(self.big_pools))}个大池' if self.big_pools else '少数大池'
        peak = self.peak_pool
        peak_text = esc(short_name(peak.banner)) if peak else '末池'
        inherit_example = ''
        if peak and peak in self.pools and self.pools.index(peak) > 0:
            previous = self.pools[self.pools.index(peak) - 1]
            inherit_example = (f'例如{short_name(previous.banner)}本池抽了 {previous.total} 抽，'
                               f'加上进场水位 {previous.initial}，进入{short_name(peak.banner)}时实际是 {peak.initial}。')
        top = self.top_pool
        top_share_label = '一池吃掉三分之二' if self.top_share >= 0.6 else (
            '一池吃掉近半' if self.top_share >= 0.45 else '亏损分散在多池')
        weapon_six = self.weapon.get('six_star') or {}
        signature = self.weapon.get('signature') or {}
        weapon_draws = int(self.weapon.get('total_draws') or 0)
        mean_closed = self.result.get('mean') is None
        scenario_closed = not (self.result.get('scoringScenario') or {}).get('enabled')
        issues = self.ledger.get('issues') or []
        unresolved = self.ledger.get('unresolvedCards') or []
        best_label = '出金数量' if self.six_score >= self.quality_score else '出 UP 质量'
        short_best = '数量' if best_label == '出金数量' else 'UP 质量'
        strong_axes = sum(1 for key, _ in AXES if as_float((self.axes.get(key) or {}).get('score')) >= 50)
        score_heading = (f'只有{short_best}站得住' if strong_axes <= 1
                         else f'{strong_axes} 轴站上中位')
        other_label = '出 UP 质量' if best_label == '出金数量' else '出金数量'
        conclusion_lede = ('把这份记录拆成三件事看：出了多少、出了什么、什么时候停。'
                           '三项里只有第一项站得住。'
                           if best_label == '出金数量' and self.quality_score < 45 and (self.tier or 0) >= 3
                           else f'把这份记录拆成三件事看：出了多少、出了什么、什么时候停。'
                                f'三项里{best_label}最强，{other_label}最弱。')
        hero_tail = ('真正拉低评分的是停点，不是运气。' if (self.tier or 0) >= 3
                     else '停点控制尚可，主要问题在出货质量。')
        reviewed = bool(self.session.get('reviewed'))
        recognition = str(self.session.get('recognitionVersion') or '—')
        recognition_short = recognition.split('-xiaoke-')[0] if '-xiaoke-' in recognition else recognition
        if not issues and not unresolved:
            review_note = ('记录中 issues / unresolvedCards 均为空，头像匹配没有待复核项；'
                           + ('但整份记录尚未人工复核（reviewed = false）。' if not reviewed
                              else '整份记录已人工复核（reviewed = true）。'))
        else:
            review_note = (f'记录中 issues {len(issues)} 项、unresolvedCards {len(unresolved)} 项，'
                           f'使用结论前请先复核；整份记录 reviewed = {str(reviewed).lower()}。')
        up_note = (f'截图统计卡的 {self.screenshot_up_average:g} 抽与逐池重建的 {self.main_up} 次 UP 口径不同，'
                   f'本页不采用该值做结论。' if self.screenshot_up_average is not None
                   else '截图统计卡与逐池重建的 UP 口径不同，本页不采用截图值做结论。')
        return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="page">

  <header class="hero">
    <div class="kicker">
      <span>ENDFIELD</span><span>/</span><span>GACHA REVIEW</span><span>/</span><span>{esc(date)}</span>
      <span class="uid">UID {esc(self.uid)}</span>
    </div>

    <h1>终末地抽卡复盘<br><span>{len(self.pools)} 池 · {self.main_draws} 抽</span></h1>
    <p class="sub">从一张小黑盒统计截图还原的完整抽卡账本：逐池出货、水位轨迹、六轴评分，以及 {f2(self.loss)} 抽期望亏损的归因。</p>

    <div class="verdict">
      <span class="big">期望亏损 {f2(self.loss)} 抽</span>
      <span class="pill">{self.tier_label} ·「{esc(self.tier_title)}」</span>
      <span class="txt">出金数量{esc(self.quantity)}，出 UP 质量{esc(self.quality)}；{hero_tail}</span>
    </div>

    <div class="stats">
      <div class="stat">
        <div class="num">{self.main_draws}<small> 抽</small></div>
        <div class="lbl">主池抽数 · 账本合计 {self.total_draws}（含 rush）</div>
      </div>
      <div class="stat alt">
        <div class="num">{self.main_six}<small> 个六星</small></div>
        <div class="lbl">{pct(self.rate_six, 2)} · 平均 {compact(self.avg_six)} 抽 / 金</div>
      </div>
      <div class="stat bad">
        <div class="num">{self.main_up}<small> UP</small> / {self.main_six - self.main_up}<small> 歪</small></div>
        <div class="lbl">歪率 {pct((self.main_six - self.main_up) / self.main_six if self.main_six else 0)} · 限定 {self.main_limited}（含 {self.limited_off} 限定歪）</div>
      </div>
      <div class="stat">
        <div class="num">{f1(self.up_score)}<small> 分</small></div>
        <div class="lbl">UP 轴参照分位 · 专武轴仅 {f1(as_float(signature.get('score')))}</div>
      </div>
    </div>
  </header>

  <nav class="toc">
    <a href="#conclusion">01 结论</a>
    <a href="#pools">02 逐池明细</a>
    <a href="#luck">03 出货与水位</a>
    <a href="#score">04 六轴评分</a>
    <a href="#loss">05 亏损归因</a>
    <a href="#data">06 数据口径</a>
  </nav>

  <main>

    <section id="conclusion">
      <div class="sec-head"><span class="sec-num">01</span><h2>结论：数量{esc(self.quantity)}，质量{esc(self.quality)}，停点{'最贵' if self.top_share >= 0.5 else '可控'}</h2></div>
      <p class="lede">{conclusion_lede}</p>

      {self.stat_cards()}

      {self.conclusion_callout()}
    </section>

    <section id="pools">
      <div class="sec-head"><span class="sec-num">02</span><h2>逐池明细</h2></div>
      <p class="lede">按时间正序排列{('（' + esc(self.pools[0].banner) + '是账号首池）') if self.pools else ''}。截图原顺序是新的在上，与这张表相反。出货格式：角色 + 池内抽数 / 当时水位。</p>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>卡池</th>
              <th>抽数</th>
              <th>六星出货</th>
              <th>UP</th>
              <th>池末水位</th>
              <th>参考停点</th>
              <th>期望亏损</th>
            </tr>
          </thead>
          <tbody>
{self.pool_rows()}
          </tbody>
        </table>
      </div>

      <p class="note">
        <strong>读表提示：</strong>「池末水位」含跨池继承{('；' + esc(inherit_example)) if inherit_example else ''}「参考停点」是评分模型按当前水位与目标算出的理想停手位置，差值只作方向参考，亏损才是模型折算后的抽数成本。
      </p>
    </section>

    <section id="luck">
      <div class="sec-head"><span class="sec-num">03</span><h2>出货与水位</h2></div>
      <p class="lede">抽数集中在{big_pool_text}，水位则被{cn_number(len(self.zero_pools))}个“零出货池”一点点推高，最后在{peak_text}一次性兑现并清空。</p>

      <div class="chart-grid">
        <figure class="chart-card">
          <figcaption><b>各池抽数</b>柱长为抽数，右侧小字为池末水位</figcaption>
          <div class="bars">
{self.draw_bars()}
          </div>
          <div class="legend"><span><i style="background:var(--accent2)"></i>主力池</span><span><i style="background:var(--accent)"></i>事故池</span><span><i style="background:rgba(154,163,178,.5)"></i>垫水/小池</span></div>
        </figure>

        <figure class="chart-card">
          <figcaption><b>水位轨迹</b>每个池结束后的累计水位（抽）</figcaption>
          <div class="svg-wrap">
{self.trail_svg()}
          </div>
          <div class="legend"><span><i style="background:var(--accent2)"></i>累计水位</span><span><i style="background:var(--accent)"></i>峰值 {max([pool.tail for pool in self.pools] or [0])}</span><span><i style="background:var(--loss)"></i>清空后 {self.pools[-1].tail if self.pools else 0}</span></div>
        </figure>
      </div>

      <figure class="chart-card" style="margin-top:14px">
        <figcaption><b>{cn_number(self.main_six)}次出金的水位</b>横轴 0–80 抽；竖线为平均 {compact(self.avg_six)} 抽</figcaption>
        <div class="bars">
{self.six_bars()}
        </div>
      </figure>

      <div class="callout good">
        <p><span class="k">水位读数：</span>平均 {compact(self.avg_six)} 抽 / 金；最高 {max(self.six_waters) if self.six_waters else '—'} 抽{self._max_water_note()}。{self._forced_note()}{cn_number(len(self.zero_pools))}个零出货池（{'、'.join(short_name(pool.banner) for pool in self.zero_pools) or '无'}）合计 {self.zero_draws} 抽，把水位从 {self.pools[0].initial if self.pools else 0} 推到 {self.peak_pool.initial if self.peak_pool else 0}。</p>
      </div>
    </section>

    <section id="score">
      <div class="sec-head"><span class="sec-num">04</span><h2>六轴评分：{score_heading}</h2></div>
      <p class="lede">分数是 0–100 的参照分位：在“同样出货”的前提下，你比多少比例的参照玩家更省抽。越高越好，不是全服排名{('，记录本身也没有计算均分' if mean_closed else '')}。</p>

      <figure class="chart-card">
        <figcaption><b>六轴参照分位</b>竖线为 50 分中位</figcaption>
        <div class="bars">
{self.axis_bars()}
        </div>
      </figure>

      <div class="grid-2" style="margin-top:14px">
        <div class="card">
          <h3>人物池：数量{esc(self.quantity_axis)}，质量{esc(self.quality_rank)}</h3>
          <p>六星数量 {f1(self.six_score)} 分，UP{' 只有 ' if self.up_score < 30 else ' '}{f1(self.up_score)}、限定 {f1(self.limited_score)}。{self.main_six} 个六星里 {self.main_six - self.main_up} 个歪；{self._up_streak_note()}</p>
        </div>
        <div class="card">
          <h3>{('武器池：数量' + weapon_state(as_float(weapon_six.get('score'), 100)) + '，专武' + weapon_state(as_float(signature.get('score'), 100))) if weapon_six else '武器池：未记录'}</h3>
          <p>{self._weapon_note()}</p>
        </div>
      </div>
    </section>

    <section id="loss">
      <div class="sec-head"><span class="sec-num">05</span><h2>亏损归因：{top_share_label}</h2></div>
      <p class="lede">期望亏损按“实际停点 vs 参考停点”折算成抽数。{esc(short_name(top.banner)) if top else '最大亏损池'}一池 {f2(top.loss) if top else '—'}，占比 {pct(self.top_share)}{'，超过其余' + cn_number(len(self.pools) - 1) + '池总和' if self.top_share >= 0.5 else ''}。</p>

      <figure class="chart-card">
        <figcaption><b>各池期望亏损</b>单位：抽</figcaption>
        <div class="bars">
{self.loss_bars()}
        </div>
      </figure>

      <div class="callout loss">
        <p><span class="k">为什么 {top.permanent if top else '—'} 抽能亏 {f2(top.loss) if top else '—'}？</span>{self._loss_explain()}</p>
      </div>

      <div class="split" style="margin-top:14px">
        <div class="table-wrap" style="max-height:none">
          <table style="min-width:520px">
            <thead><tr><th>问题类型</th><th>涉及池</th><th>合计亏损</th></tr></thead>
            <tbody>
{self.cause_rows()}
            </tbody>
          </table>
        </div>
        <div class="kv">
          <div><span>规划期望亏损</span><span>{f2(self.loss)} 抽</span></div>
          <div><span>观测口径亏损</span><span>{f2(self.observed_loss)} 抽</span></div>
          <div><span>观测口径标准值</span><span>{self.standard:g} 抽</span></div>
          <div><span>机会亏损</span><span>{compact(self.opportunity)}</span></div>
          <div><span>档位</span><span>{self.tier_text}</span></div>
        </div>
      </div>
    </section>

    <section id="data" style="border-bottom:none">
      <div class="sec-head"><span class="sec-num">06</span><h2>数据口径与可信度</h2></div>
      <p class="lede">本页所有数字来自抽卡评分工具导出的 JSON，没有做游戏内二次推断。下面几条决定了它能怎么用、不能怎么用。</p>

      <div class="split">
        <div class="kv">
          <div><span>来源文件</span><span>{esc(self.source_name)}</span></div>
          <div><span>Schema</span><span>{esc(self.session.get('schemaVersion', '—'))} · rev {esc(self.session.get('revision', '—'))}</span></div>
          <div><span>账号</span><span>UID {esc(self.uid)}{(' / ' + esc(self.nickname)) if self.nickname else ''}</span></div>
          <div><span>来源截图</span><span>{esc(self.source_image or '—')}</span></div>
          <div><span>识别版本</span><span title="{esc(recognition)}">{esc(recognition_short)}</span></div>
          <div><span>记录状态</span><span>reviewed = {esc(str(reviewed).lower())}</span></div>
          <div><span>生成时间</span><span>{esc(time_text(self.updated) if isinstance(self.updated, (int, float)) else '—')}</span></div>
        </div>
        <div class="card">
          <h3>三条使用边界</h3>
          <p style="margin-bottom:10px"><strong>分数</strong>是模型参照分位，不是全服排名{('；记录关闭了六维均分与情景模拟' if mean_closed and scenario_closed else '')}。</p>
          <p style="margin-bottom:10px"><strong>亏损</strong>有两套口径：规划期望 {f2(self.loss)} 抽（本页主口径）与观测亏损 {f2(self.observed_loss)} 抽（标准值 {self.standard:g}），不要混用。</p>
          <p style="margin-bottom:0"><strong>UP 平均</strong>：{esc(up_note)}</p>
        </div>
      </div>

      <p class="note" style="margin-top:18px">
        {esc(review_note)}
        水位、120 抽保底等机制来自该评分模型对游戏规则与本次账本的建模，不是官方规则文档原文。
      </p>
    </section>

  </main>

  <footer>
    <div class="line">
      <span>终末地抽卡复盘 · {esc(date)}</span>
      <span>数据来自抽卡评分记录 JSON · 零外部依赖，可离线打开与转发</span>
    </div>
  </footer>

</div>
</body>
</html>
'''

    # ------------------------------------------------------------- fragments
    def _max_water_note(self):
        if not self.six_waters:
            return ''
        maximum = max(self.six_waters)
        count = self.six_waters.count(maximum)
        note = '' if count == 1 else f'出现{cn_number(count)}次' if count <= 10 else f'出现 {count} 次'
        if note and maximum < 79:
            note += '，没有触及更高保底'
        return note

    def _forced_note(self):
        if not self.forced_entries:
            return ''
        return '唯一一次 120 抽属于“首 UP 保底”，不是硬水位。' if len(self.forced_entries) == 1 \
            else f'共 {len(self.forced_entries)} 次 120 抽属于“首 UP 保底”，不是硬水位。'

    def _streak(self):
        best = max(self.pools, key=lambda pool: len(pool.off_entries), default=None)
        if not best or len(best.off_entries) < 2:
            return None
        run = longest = 0
        for entry in best.main_entries:
            run = run + 1 if entry.off else 0
            longest = max(longest, run)
        forced = next((entry for entry in best.main_entries if entry.forced), None)
        return best, longest, forced

    def _up_streak_note(self):
        streak = self._streak()
        if not streak:
            return ''
        best, longest, forced = streak
        tail = f'，最后靠 120 保底才拿到{esc(forced.character)}' if forced else ''
        return f'{esc(best.banner)}连续 {longest} 个歪{tail}。'

    def _weapon_note(self):
        six = self.weapon.get('six_star') or {}
        signature = self.weapon.get('signature') or {}
        if not six:
            return '这份记录没有武器池数据，武器两轴留空。'
        draws = int(self.weapon.get('total_draws') or 0)
        score = as_float(signature.get('score'))
        scores = [as_float((self.axes.get(key) or {}).get('score')) for key, _ in AXES
                  if isinstance((self.axes.get(key) or {}).get('score'), (int, float))]
        extreme = f'，约 {100 - score:.1f}% 的参照玩家更好' if score else ''
        if scores and score == min(scores):
            extreme += '，是全部六轴里最极端的一项'
        only = '只有 ' if score < 30 else ''
        return (f'{draws} 抽 {int(six.get("count") or 0)} 把六星武器（{pct(as_float(six.get("rate")))}，'
                f'参照期望 {pct(as_float(six.get("reference_expected_rate")), 2)}）；专武{only}'
                f'{int(signature.get("count") or 0)} 把（{pct(as_float(signature.get("rate")), 2)}）'
                f'{extreme}。')

    def _loss_explain(self):
        top = self.top_pool
        if not top:
            return '没有可归因的卡池。'
        first_off = top.off_entries[0] if top.off_entries else None
        if first_off:
            return (f'{esc(short_name(top.banner))}是带着 {top.initial} 水位进场的。{first_off.pulls} 抽出'
                    f'{esc(first_off.character)}（歪），水位被兑现并清零；随后又继续到 {top.total} 抽，'
                    f'留下 {top.tail} 水位。模型把“{top.initial} 水位价值 + {top.permanent} 抽自费 + '
                    f'{"未拿到目标" if not top.has_up else "拿到目标后继续"}”一起折算，才有了 {f2(top.loss)} 这个数字。'
                    '水位越深，停错一步越贵。')
        return (f'{esc(short_name(top.banner))}带着 {top.initial} 水位进场，停在 {top.total} 抽，留下 {top.tail} 水位；'
                f'模型折算后的期望亏损是 {f2(top.loss)} 抽。')


def render_review(session, source_name='抽卡评分记录.json'):
    if not isinstance(session, dict):
        raise ValueError('输入必须是抽卡评分记录 JSON 对象。')
    if not session.get('ledger'):
        raise ValueError('记录缺少 ledger，无法生成复盘页。')
    if not session.get('result'):
        raise ValueError('记录缺少 result，请先在抽卡评分工具中完成评分再导出。')
    return Review(session, source_name).render()


def main(argv=None):
    parser = argparse.ArgumentParser(description='从抽卡评分记录 JSON 生成离线复盘页。')
    parser.add_argument('input', type=Path, help='抽卡评分记录 JSON')
    parser.add_argument('--out', type=Path, help='输出 HTML（默认 <输入名>-review.html）')
    args = parser.parse_args(argv)
    try:
        session = json.loads(args.input.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        print(f'读取记录失败：{exc}', file=sys.stderr)
        return 2
    try:
        page = render_review(session, args.input.name)
    except ValueError as exc:
        print(f'生成失败：{exc}', file=sys.stderr)
        return 2
    output = args.out or args.input.with_name(f'{args.input.stem}-review.html')
    output.write_text(page, encoding='utf-8')
    print(f'已生成 {output}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
