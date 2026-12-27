#!/usr/bin/env python3
"""Launch a headless Rhino job through /runscript and wait for its done marker.

Why: COM automation (GetActiveObject / Dispatch) is unreliable when several
Rhino instances or the GUI are open, and keyboard injection is fragile. A fresh
`Rhino.exe /nosplash /notemplate /runscript="..."` instance is deterministic.

Usage:
    python run_rhino_job.py --rhino "C:/Program Files/Rhino 9/System/Rhino.exe" \
        --script rhino_zone.py --config C:/work/aroma/zones.json [--open C:/work/aroma/source_copy.3dm] [--timeout 300]

The config JSON must contain "work_dir". Logs are read from
<work_dir>/<script_stem>_log.txt and the job result from <script_stem>_done.txt.
"""
import argparse
import ctypes
import json
import os
import subprocess
import sys
import time

DONE_OK = 'OK'


def _short_path(path):
    """Return an 8.3 (space-free) path on Windows when the path contains spaces."""
    if os.name != 'nt' or ' ' not in path:
        return path
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024)
        if n:
            return buf.value
    except Exception:
        pass
    return path


def run_job(rhino, script, config, open_3dm=None, timeout=300, extra_env=None, quiet=False):
    script = os.path.abspath(script)
    config = os.path.abspath(config)
    with open(config, 'r', encoding='utf-8') as f:
        cfg = json.load(f)
    work = cfg['work_dir']
    if not os.path.isdir(work):
        os.makedirs(work)
    stem = os.path.splitext(os.path.basename(script))[0]
    log_path = os.path.join(work, stem + '_log.txt')
    done_path = os.path.join(work, stem + '_done.txt')
    for p in (log_path, done_path):
        if os.path.exists(p):
            os.remove(p)

    parts = []
    if open_3dm:
        open_3dm = os.path.abspath(open_3dm)
        if not os.path.exists(open_3dm):
            raise FileNotFoundError(open_3dm)
        parts.append('_-Open ' + _short_path(open_3dm))
    parts.append('_-RunPythonScript ' + _short_path(script))
    macro = ' '.join(parts)
    cmdline = '"%s" /nosplash /notemplate /runscript="%s"' % (rhino, macro)

    env = dict(os.environ)
    env['RBR_CFG'] = config
    if extra_env:
        env.update(extra_env)

    if not quiet:
        print('[rhino-job] %s' % os.path.basename(script))
        print('[rhino-job] cmd: %s' % cmdline)
    t0 = time.time()
    proc = subprocess.Popen(cmdline, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    done = None
    timed_out = False
    try:
        while time.time() - t0 < timeout:
            if os.path.exists(done_path):
                with open(done_path, 'r', encoding='utf-8', errors='replace') as f:
                    done = f.read().strip()
                if done:
                    break
            if proc.poll() is not None and not os.path.exists(done_path):
                # process exited before writing a marker
                time.sleep(1.0)
                if os.path.exists(done_path):
                    with open(done_path, 'r', encoding='utf-8', errors='replace') as f:
                        done = f.read().strip()
                break
            time.sleep(0.5)
        if done is None:
            timed_out = True
    finally:
        time.sleep(1.2)  # let the script finish flushing the log
        if proc.poll() is None:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                proc.kill()
        try:
            proc.wait(timeout=10)
        except Exception:
            pass

    log = ''
    if os.path.exists(log_path):
        with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
            log = f.read()
    elapsed = time.time() - t0
    if not quiet:
        print('[rhino-job] elapsed %.1fs | done=%s' % (elapsed, done if done else ('TIMEOUT' if timed_out else 'NO MARKER')))
        if log:
            print('----- %s -----' % os.path.basename(log_path))
            print(log)
            print('----- end log -----')
    ok = bool(done) and done.startswith(DONE_OK)
    return {'ok': ok, 'done': done, 'log': log, 'elapsed': elapsed, 'timed_out': timed_out, 'log_path': log_path, 'done_path': done_path}


def main():
    ap = argparse.ArgumentParser(description='Run a Rhino script headlessly via /runscript and wait for its marker.')
    ap.add_argument('--rhino', default=os.environ.get('RHINO_EXE', 'D:/Rhino 9/System/Rhino.exe'))
    ap.add_argument('--script', required=True)
    ap.add_argument('--config', required=True)
    ap.add_argument('--open', dest='open_3dm', default=None, help='3dm file to open before running the script')
    ap.add_argument('--timeout', type=float, default=300)
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args()
    if not os.path.exists(a.rhino):
        print('Rhino executable not found: %s (use --rhino or set RHINO_EXE)' % a.rhino, file=sys.stderr)
        sys.exit(2)
    r = run_job(a.rhino, a.script, a.config, a.open_3dm, a.timeout, quiet=a.quiet)
    sys.exit(0 if r['ok'] else 1)


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    main()
