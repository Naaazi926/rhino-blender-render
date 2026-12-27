# -*- coding: utf-8 -*-
"""Stage 3 - render the shots defined in shots.json (preview or final).

Headless:
    blender -b <work>/scene.blend -P blender_shots.py -- shots.json --preview
    blender -b <work>/scene.blend -P blender_shots.py -- shots.json --final
Inside a live Blender (BlenderMCP) with scene.blend loaded:
    blender_mcp.py run blender_shots.py shots.json --preview [--only 03]

Preview renders at low resolution/samples into preview_dir (same file names as
the final shots) so a contact sheet can be reviewed before spending time on
final renders. Final renders go to output_dir (+ optional archive_dir copy).

Per shot: camera can use the saved hero camera ("use_hero": true) or an explicit
az/el/dist/lens/target; "hide_env" hides background groups (wall_window,
curtains, props, mist or object names); "backdrop": true reveals the warm
gradient studio backdrop (pair it with hide_env wall_window + curtains).
The hero camera, visibility flags and render settings are restored afterwards,
so the .blend on disk is never modified by this script.
"""
import bpy
import json
import math
import os
import shutil
import sys
import time
import traceback
from mathutils import Vector

ENV_GROUPS = ('wall_window', 'curtains', 'props', 'mist')


def script_args():
    if '--' in sys.argv:
        return sys.argv[sys.argv.index('--') + 1:]
    return sys.argv[1:]


def resolve_env(group):
    names = []
    if group == 'wall_window':
        names = [n for n in ('SCN_WallPlane', 'SCN_WindowGlow') if bpy.data.objects.get(n)]
    elif group == 'curtains':
        names = [o.name for o in bpy.data.objects if o.name.startswith('PROP_Curtain')]
    elif group == 'mist':
        names = [o.name for o in bpy.data.objects if o.name.startswith('PROP_Mist')]
    elif group == 'props':
        names = [o.name for o in bpy.data.objects if o.name.startswith('PROP_') and not o.name.startswith(('PROP_Curtain', 'PROP_Mist'))]
    elif bpy.data.objects.get(group) is not None:
        names = [group]
    return names


def set_camera(cam, az_deg, el_deg, dist, lens, target):
    az = math.radians(az_deg); el = math.radians(el_deg)
    t = Vector(target)
    loc = Vector((dist * math.cos(el) * math.cos(az), -dist * math.cos(el) * math.sin(az), t.z + dist * math.sin(el)))
    cam.location = loc
    cam.rotation_euler = (t - loc).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = lens
    return loc


def place_backdrop(az_deg, bcfg):
    ob = bpy.data.objects.get('SCN_ShotBackdrop')
    if ob is None:
        return False
    if not isinstance(bcfg, dict):
        bcfg = {}
    radius = float(bcfg.get('radius', 2.4))
    zcenter = float(bcfg.get('zcenter', 1.05))
    tgt = bcfg.get('target', [0.0, 0.0, 0.048])
    az = math.radians(az_deg)
    ob.location = (tgt[0] - math.cos(az) * radius, tgt[1] + math.sin(az) * radius, zcenter)
    ob.rotation_euler = (math.radians(90), 0.0, math.radians(90.0 - az_deg))
    ob.hide_render = False
    return True


def hide_backdrop():
    ob = bpy.data.objects.get('SCN_ShotBackdrop')
    if ob is not None:
        ob.hide_render = True


def ensure_gpu():
    sc = bpy.context.scene
    if sc.render.engine != 'CYCLES':
        return
    try:
        cp = bpy.context.preferences.addons['cycles'].preferences
        cp.compute_device_type = 'OPTIX'
        cp.get_devices()
        for d in cp.devices:
            d.use = d.type in ('OPTIX', 'CUDA')
        if not any(d.use for d in cp.devices):
            sc.cycles.device = 'CPU'
        elif sc.cycles.device != 'CPU':
            sc.cycles.device = 'GPU'
    except Exception as e:
        print('gpu note:', e)


def main():
    args = script_args()
    if not args:
        raise SystemExit('usage: blender_shots.py <shots.json> [--preview|--final] [--only substr]')
    shots_path = os.path.abspath(args[0])
    mode = 'final' if '--final' in args else 'preview'
    only = None
    if '--only' in args:
        i = args.index('--only')
        only = args[i + 1] if i + 1 < len(args) else None
    with open(shots_path, 'r', encoding='utf-8') as f:
        cfg = json.load(f)
    base = os.path.dirname(shots_path)

    def resolve(p, default=None):
        if p is None:
            return default
        p = os.path.expanduser(p)
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))

    sc = bpy.context.scene
    cam = bpy.data.objects.get('CAM_Hero')
    if cam is None:
        raise RuntimeError('CAM_Hero not found in the opened scene (open scene.blend first)')
    ensure_gpu()

    out_dir = resolve(cfg.get('output_dir', 'out'))
    preview_dir = resolve(cfg.get('preview_dir', 'preview'))
    archive_dir = resolve(cfg.get('archive_dir')) if cfg.get('archive_dir') else None
    report_path = resolve(cfg.get('report', 'shots_report.json'))
    target_dir = preview_dir if mode == 'preview' else out_dir
    if not os.path.isdir(target_dir):
        os.makedirs(target_dir)

    mcfg = dict(cfg.get('preview' if mode == 'preview' else 'final', {}) or {})
    res = int(cfg.get('_res', mcfg.get('res', 512 if mode == 'preview' else 1536)))
    samples = int(mcfg.get('samples', 24 if mode == 'preview' else 192))
    threshold = float(mcfg.get('threshold', 0.04 if mode == 'preview' else 0.012))

    # save scene state to restore afterwards
    hero_loc = cam.location.copy(); hero_rot = cam.rotation_euler.copy(); hero_lens = cam.data.lens
    hero_fstop = cam.data.dof.aperture_fstop
    orig_render = {
        'res_x': sc.render.resolution_x, 'res_y': sc.render.resolution_y, 'samples': sc.cycles.samples,
        'threshold': sc.cycles.adaptive_threshold, 'filepath': sc.render.filepath,
    }

    # collect env objects that any shot may hide, remember their hide_render state
    env_names = set()
    for s in cfg.get('shots', []):
        for g in s.get('hide_env', []) or []:
            env_names.update(resolve_env(g))
    orig_hide = dict((n, bool(bpy.data.objects[n].hide_render)) for n in env_names if n in bpy.data.objects)

    def reset_env():
        for n, v in orig_hide.items():
            bpy.data.objects[n].hide_render = v
        hide_backdrop()

    sc.render.resolution_x = res
    sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = threshold
    sc.cycles.use_denoising = True
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGB'
    sc.render.image_settings.color_depth = '8'

    results = []
    t_all = time.time()
    try:
        for s in cfg.get('shots', []):
            fname = s['file']
            if only and only.lower() not in fname.lower():
                continue
            stem = os.path.splitext(fname)[0]
            out_path = os.path.join(target_dir, stem + '.png')
            reset_env()
            cam.data.dof.aperture_fstop = hero_fstop
            tgt = s.get('target', cfg.get('default_target', [0.0, 0.0, 0.048]))
            entry = {'file': fname, 'mode': mode, 'path': out_path, 'ok': False}
            try:
                if s.get('use_hero'):
                    cam.location = hero_loc; cam.rotation_euler = hero_rot; cam.data.lens = hero_lens
                    entry['camera'] = 'hero'
                else:
                    loc = set_camera(cam, float(s['az']), float(s['el']), float(s['dist']), float(s['lens']), tgt)
                    entry['camera'] = {'az': s['az'], 'el': s['el'], 'dist': s['dist'], 'lens': s['lens'], 'target': tgt, 'loc': [round(v, 4) for v in loc]}
                    if s.get('fstop') is not None:
                        cam.data.dof.aperture_fstop = float(s['fstop'])
                for g in s.get('hide_env', []) or []:
                    for n in resolve_env(g):
                        bpy.data.objects[n].hide_render = True
                if s.get('backdrop'):
                    entry['backdrop'] = place_backdrop(float(s.get('az', 0.0)), s.get('backdrop'))
                sc.render.filepath = out_path
                bpy.context.view_layer.update()
                t0 = time.time()
                bpy.ops.render.render(write_still=True)
                dt = time.time() - t0
                ok = os.path.exists(out_path) and os.path.getsize(out_path) > 0
                entry.update({'ok': ok, 'seconds': round(dt, 1), 'bytes': os.path.getsize(out_path) if ok else 0})
                if ok and mode == 'final' and archive_dir:
                    os.makedirs(archive_dir, exist_ok=True)
                    shutil.copy2(out_path, os.path.join(archive_dir, os.path.basename(out_path)))
                    entry['archived_to'] = os.path.join(archive_dir, os.path.basename(out_path))
                print('SHOT %s %s [%s] %.1fs bytes=%s%s' % (
                    'OK' if ok else 'FAIL', stem.encode('ascii', 'replace').decode('ascii'), mode, dt, entry.get('bytes', 0),
                    (' archived' if entry.get('archived_to') else '')))
            except Exception:
                entry['error'] = traceback.format_exc()
                print('SHOT ERROR', fname.encode('ascii', 'replace').decode('ascii'))
                print(entry['error'])
            results.append(entry)
    finally:
        # restore everything, the on-disk .blend stays the hero look-dev scene
        reset_env()
        cam.location = hero_loc; cam.rotation_euler = hero_rot; cam.data.lens = hero_lens
        cam.data.dof.aperture_fstop = hero_fstop
        sc.render.resolution_x = orig_render['res_x']; sc.render.resolution_y = orig_render['res_y']
        sc.cycles.samples = orig_render['samples']; sc.cycles.adaptive_threshold = orig_render['threshold']
        sc.render.filepath = orig_render['filepath']

    report = {'ok': all(r['ok'] for r in results) and len(results) > 0, 'mode': mode, 'only': only, 'shots_config': shots_path,
              'resolution': res, 'samples': samples, 'threshold': threshold, 'elapsed': round(time.time() - t_all, 1), 'results': results}
    rdir = os.path.dirname(report_path)
    if rdir and not os.path.isdir(rdir):
        os.makedirs(rdir)
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print('SHOTS_DONE mode=%s ok=%s shots=%d elapsed=%.1fs report=%s' % (mode, report['ok'], len(results), report['elapsed'], report_path))
    if not report['ok']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
