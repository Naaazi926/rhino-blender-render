#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tiny client for the BlenderMCP socket (127.0.0.1:9876 by default).

The BlenderMCP add-on listens on a TCP port and speaks one JSON message per
connection: {"type": "<command>", "params": {...}} -> JSON reply.
This helper runs any Python snippet inside the *running* Blender GUI, which is
what makes interactive look-dev fast (no re-launch, no file reload).

Usage (run with any Python 3, e.g. Blender's bundled python):
    python blender_mcp.py ping
    python blender_mcp.py info
    python blender_mcp.py code <snippet.py> [timeout_seconds]
    python blender_mcp.py run <script.py> [-- arg1 arg2 ...] [--timeout N]

Environment:
    BLENDER_MCP_HOST (default 127.0.0.1)
    BLENDER_MCP_PORT (default 9876)

Notes:
  * `run` executes the script text with __name__ == '__main__' and sys.argv
    set to ['<script>', '--', ...], so scripts written for
      blender -b file.blend -P script.py -- args
    work unchanged inside the live session.
  * stdout of the snippet is captured and returned in the reply as 'result'
    (BlenderMCP) or 'output' / 'error' depending on the add-on version.
"""
import json
import os
import socket
import sys
import time

HOST = os.environ.get('BLENDER_MCP_HOST', '127.0.0.1')
PORT = int(os.environ.get('BLENDER_MCP_PORT', '9876'))


def send(cmd_type, params=None, timeout=120, host=None, port=None):
    host = host or HOST
    port = int(port or PORT)
    s = socket.create_connection((host, port), timeout=10)
    s.settimeout(timeout)
    try:
        payload = json.dumps({'type': cmd_type, 'params': params or {}}).encode('utf-8')
        s.sendall(payload)
        buf = b''
        while True:
            data = s.recv(65536)
            if not data:
                break
            buf += data
            try:
                return json.loads(buf.decode('utf-8'))
            except Exception:
                continue
        raise RuntimeError('no complete response: %r' % buf[:300])
    finally:
        try:
            s.close()
        except Exception:
            pass


def _result_text(r):
    if not isinstance(r, dict):
        return str(r)
    for k in ('result', 'output', 'message', 'error'):
        if k in r and r[k] not in (None, ''):
            return str(r[k])
    return json.dumps(r, ensure_ascii=False)


def run_code(code, timeout=120):
    return send('execute_code', {'code': code}, timeout=timeout)


def run_script(script_path, script_args=None, timeout=300):
    with open(script_path, 'r', encoding='utf-8') as f:
        code = f.read()
    args = list(script_args or [])
    wrapper = (
        "import sys, runpy\n"
        "_p = %r\n"
        "sys.argv = [_p, '--'] + %r\n"
        "runpy.run_path(_p, run_name='__main__')\n"
    ) % (os.path.abspath(script_path), args)
    return run_code(wrapper, timeout=timeout)


def wait_until_ready(timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            send('ping', timeout=3)
            return True
        except Exception:
            time.sleep(1.0)
    return False


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    mode = sys.argv[1]
    try:
        if mode == 'ping':
            print(json.dumps(send('ping'), ensure_ascii=False))
        elif mode == 'info':
            print(json.dumps(send('get_addon_info'), ensure_ascii=False))
            print(json.dumps(send('get_scene_info'), ensure_ascii=False)[:3000])
        elif mode == 'code':
            timeout = float(sys.argv[3]) if len(sys.argv) > 3 else 120
            with open(sys.argv[2], 'r', encoding='utf-8') as f:
                code = f.read()
            r = run_code(code, timeout=timeout)
            print(json.dumps(r, ensure_ascii=False) if not isinstance(r, dict) or r.get('status') != 'success' else _result_text(r))
            if isinstance(r, dict) and r.get('status') == 'error':
                sys.exit(1)
        elif mode == 'run':
            script = sys.argv[2]
            rest = sys.argv[3:]
            timeout = 300.0
            if '--timeout' in rest:
                i = rest.index('--timeout')
                timeout = float(rest[i + 1])
                rest = rest[:i] + rest[i + 2:]
            if rest and rest[0] == '--':
                rest = rest[1:]
            r = run_script(script, rest, timeout=timeout)
            text = _result_text(r)
            print(text)
            if isinstance(r, dict) and (r.get('status') == 'error' or (r.get('status') != 'success' and r.get('error'))):
                sys.exit(1)
        else:
            print('unknown mode: %s' % mode)
            sys.exit(2)
    except Exception as e:
        print('ERROR: %s (is Blender running with the BlenderMCP add-on enabled on %s:%s?)' % (e, HOST, PORT), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
