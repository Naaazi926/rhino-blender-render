#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build legend_data.json (input of make_legend.ps1) from zones.json + report.json.

    python make_legend_data.py --zones zones.json --report report.json \
        --title "香薰机 · 渲染分区配色图例" --subtitle "..." --footer "..." \
        --out legend_data.json

Everything in zones.json that is legend-relevant is used:
  * layers with "parent" -> grouped into sections of their parent (one section
    per parent that has children);
  * layers without "parent" -> their own section ("ungrouped");
  * hidden_reference -> its own section;
  * rows: [hex, key, name, object_count, note]  where note comes from
    layer["note"] (or material description fallback).

Optional per-layer fields used here:
  "legend_name": display name in the legend (defaults to layer name), and
  "note": short description of the material / role in the render.
Object counts come from report.json["verify"]["zone_counts"] (written by
rhino_zone.py); when absent they fall back to layer["expect"] or "?".
"""
import argparse
import json
import os
import sys


def load(path):
    with open(path, 'r', encoding='utf-8-sig') as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--zones', required=True)
    ap.add_argument('--report', default=None)
    ap.add_argument('--title', default='渲染分区配色图例')
    ap.add_argument('--subtitle', default='')
    ap.add_argument('--footer', default='色块为 Rhino 图层显示色（sRGB）；Blender 场景按同一套分区重建 PBR 材质。')
    ap.add_argument('--headers', default='色块,编号,分区 / 图层名称,HEX,对象数,材质定位与渲染表现')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()

    z = load(a.zones)
    counts = {}
    if a.report and os.path.exists(a.report):
        rep = load(a.report)
        counts = (rep.get('verify') or {}).get('zone_counts') or rep.get('zones') or {}

    def cnt(ld):
        k = ld['key']
        if k in counts:
            return str(counts[k])
        if ld.get('expect') is not None:
            return str(ld['expect'])
        return '?'

    layers = z.get('layers', [])
    parents = {ld['key']: ld for ld in layers if ld.get('parent_children') or (not ld.get('match') and not ld.get('parent'))}
    # a layer is a parent when another layer points to it via "parent"
    parent_keys = []
    for ld in layers:
        p = ld.get('parent')
        if p and p not in parent_keys:
            parent_keys.append(p)
    children = {p: [ld for ld in layers if ld.get('parent') == p] for p in parent_keys}
    by_key = {ld['key']: ld for ld in layers}

    sections = []
    for p in parent_keys:
        pl = by_key.get(p, {})
        kids = children[p]
        rows = [[ld['hex'], ld['key'], ld.get('legend_name') or ld['name'], cnt(ld), ld.get('note', '')] for ld in kids]
        known = [int(r[3]) for r in rows if r[3].isdigit()]
        n_txt = str(sum(known)) if known else '?'
        title = '%s · %s（%s）· 共 %s 个对象' % (
            pl.get('legend_group', pl['name']), p, '–'.join([kids[0]['key'], kids[-1]['key']]) if len(kids) > 1 else kids[0]['key'],
            n_txt)
        sections.append({'title': title, 'rows': rows})

    loose = [ld for ld in layers if ld.get('match') and not ld.get('parent')]
    if loose:
        rows = [[ld['hex'], ld['key'], ld.get('legend_name') or ld['name'], cnt(ld), ld.get('note', '')] for ld in loose]
        known = [int(r[3]) for r in rows if r[3].isdigit()]
        sections.append({'title': '独立分区 · 共 %s 个对象' % (str(sum(known)) if known else '?'), 'rows': rows})

    href = z.get('hidden_reference')
    if href:
        n = '?'
        if a.report and os.path.exists(a.report):
            rep = load(a.report)
            h = (rep.get('hidden_reference') or {}).get('objects')
            if h is not None:
                n = str(h)
        sections.append({'title': '原始隐藏参考', 'rows': [[href.get('hex', '#8C8C8C'), href.get('key', '99'),
                                                           href.get('name', 'hidden reference'), n,
                                                           href.get('note', '原始隐藏对象统一移入本层：图层隐藏 + 锁定，不参与渲染')]]})

    data = {
        'title': a.title, 'subtitle': a.subtitle, 'headers': a.headers.split(','),
        'sections': sections, 'footer': a.footer,
    }
    d = os.path.dirname(os.path.abspath(a.out))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print('legend_data -> %s (%d sections, %d rows)' % (a.out, len(sections), sum(len(s['rows']) for s in sections)))


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    main()
