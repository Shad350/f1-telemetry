import os
import sys
import gc
import json
import math
import time
import datetime
import urllib.request
import urllib.parse
from flask import Flask, jsonify, request, Response

try:
    import fastf1
    import fastf1.plotting
    HAS_FASTF1 = True
except ImportError:
    HAS_FASTF1 = False

app = Flask(__name__)

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'f1_cache')
os.makedirs(CACHE_DIR, exist_ok=True)
if HAS_FASTF1:
    try:
        fastf1.Cache.enable_cache(CACHE_DIR)
    except Exception:
        pass


class CircuitEngine:
    MV_KEYS = {
        'bahrain': 63, 'sakhir': 63, 'jeddah': 149, 'saudi': 149,
        'melbourne': 1, 'albert_park': 1, 'australian': 1,
        'suzuka': 46, 'japanese': 46, 'shanghai': 7, 'chinese': 7,
        'miami': 151, 'imola': 6, 'emilia': 6, 'monaco': 22, 'monte_carlo': 22,
        'montreal': 23, 'villeneuve': 23, 'canadian': 23,
        'barcelona': 15, 'catalunya': 15, 'spanish': 15,
        'spielberg': 19, 'red_bull_ring': 19, 'austrian': 19,
        'silverstone': 2, 'british': 2, 'hungaroring': 14, 'hungarian': 14,
        'spa': 7, 'francorchamps': 7, 'belgian': 7,
        'zandvoort': 55, 'dutch': 55, 'monza': 39, 'italian': 39,
        'baku': 144, 'azerbaijan': 144, 'singapore': 61, 'marina_bay': 61,
        'austin': 9, 'cota': 9, 'americas': 9, 'united_states': 9,
        'mexico': 65, 'rodriguez': 65, 'interlagos': 14, 'brazilian': 14,
        'sao_paulo': 14, 'las_vegas': 152, 'vegas': 152,
        'losail': 150, 'lusail': 150, 'qatar': 150,
        'yas_marina': 70, 'abu_dhabi': 70, 'portimao': 145, 'algarve': 145,
        'mugello': 146, 'sochi': 137, 'istanbul': 58, 'hockenheim': 10,
        'nurburgring': 17, 'sepang': 48, 'valencia': 64, 'magny_cours': 4,
        'indianapolis': 11, 'fuji': 47
    }

    @classmethod
    def get_mv_key(cls, circuit_name):
        low = circuit_name.lower().replace(' ', '_').replace('-', '_')
        for k, v in cls.MV_KEYS.items():
            if k in low:
                return v
        return None

    @classmethod
    def fetch_multiviewer_circuit(cls, circuit_key, year):
        urls = [
            'https://api.multiviewer.app/api/v1/circuits/{}/{}'.format(circuit_key, year),
            'https://api.multiviewer.app/api/v1/circuits/{}/2023'.format(circuit_key)
        ]
        for url in urls:
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'F1PitWall/4.0'})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode('utf-8'))
                        x = data.get('x', [])
                        y = data.get('y', [])
                        if len(x) > 30 and len(x) == len(y):
                            return cls.process_raw_points(x, y, data.get('corners', []))
            except Exception:
                continue
        return None

    @classmethod
    def fetch_geojson_circuit(cls, circuit_name):
        url = 'https://raw.githubusercontent.com/bacinger/f1-circuits/master/f1-circuits.geojson'
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'F1PitWall/4.0'})
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode('utf-8'))
                    low = circuit_name.lower()
                    best_match = None
                    for feat in data.get('features', []):
                        props = feat.get('properties', {})
                        name = props.get('name', '').lower()
                        loc = props.get('location', '').lower()
                        id_ = props.get('id', '').lower()
                        if any(k in name or k in loc or k in id_ for k in low.split()):
                            best_match = feat
                            break
                    if best_match:
                        geom = best_match.get('geometry', {})
                        gtype = geom.get('type')
                        coords = geom.get('coordinates', [])
                        pts = []
                        if gtype == 'LineString':
                            pts = coords
                        elif gtype == 'MultiLineString':
                            pts = cls.stitch_multilinestring(coords)
                        elif gtype == 'Polygon' and coords:
                            pts = coords[0]
                        if len(pts) > 20:
                            xs = [p[0] for p in pts]
                            ys = [p[1] for p in pts]
                            return cls.process_raw_points(xs, ys, [])
        except Exception:
            pass
        return None

    @classmethod
    def stitch_multilinestring(cls, segments):
        if not segments:
            return []
        segs = [list(s) for s in segments if len(s) > 1]
        if not segs:
            return []
        stitched = segs.pop(0)
        while segs:
            last = stitched[-1]
            best_idx = 0
            best_dist = 1e9
            flip = False
            for i, seg in enumerate(segs):
                d_start = math.hypot(last[0] - seg[0][0], last[1] - seg[0][1])
                d_end = math.hypot(last[0] - seg[-1][0], last[1] - seg[-1][1])
                if d_start < best_dist:
                    best_dist = d_start
                    best_idx = i
                    flip = False
                if d_end < best_dist:
                    best_dist = d_end
                    best_idx = i
                    flip = True
            nxt = segs.pop(best_idx)
            if flip:
                nxt.reverse()
            stitched.extend(nxt)
        return stitched

    @classmethod
    def process_raw_points(cls, xs, ys, raw_corners):
        n = len(xs)
        if n < 10:
            return None
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        dx = (max_x - min_x) or 1.0
        dy = (max_y - min_y) or 1.0
        cx = (min_x + max_x) / 2.0
        cy = (min_y + max_y) / 2.0
        scale = max(dx, dy) / 2.0
        norm_x = [(x - cx) / scale for x in xs]
        norm_y = [(y - cy) / scale for y in ys]

        dense_x, dense_y = cls.smooth_resample_track(norm_x, norm_y, 800)
        corners = []
        if raw_corners:
            for c in raw_corners:
                track_pct = c.get('trackPosition', {}).get('percentage', 0.0)
                corners.append({
                    'number': str(c.get('number', '')),
                    'letter': c.get('letter', ''),
                    'index': int((track_pct % 1.0) * (len(dense_x) - 1))
                })
        else:
            corners = cls.detect_corners(dense_x, dense_y)

        return {'x': dense_x, 'y': dense_y, 'corners': corners}

    @classmethod
    def smooth_resample_track(cls, x, y, num_points=800):
        n = len(x)
        dists = [0.0]
        for i in range(1, n):
            dists.append(dists[-1] + math.hypot(x[i] - x[i-1], y[i] - y[i-1]))
        total_len = dists[-1] + math.hypot(x[0] - x[-1], y[0] - y[-1])
        if total_len <= 0.0001:
            return x, y

        step = total_len / float(num_points)
        res_x = []
        res_y = []
        cur_idx = 0
        for p in range(num_points):
            target_d = p * step
            while cur_idx < n - 1 and dists[cur_idx + 1] < target_d:
                cur_idx += 1
            if cur_idx >= n - 1:
                i0 = cur_idx
                i1 = 0
                seg_len = math.hypot(x[i1] - x[i0], y[i1] - y[i0]) or 0.0001
                frac = max(0.0, min(1.0, (target_d - dists[i0]) / seg_len))
            else:
                i0 = cur_idx
                i1 = cur_idx + 1
                seg_len = dists[i1] - dists[i0] or 0.0001
                frac = max(0.0, min(1.0, (target_d - dists[i0]) / seg_len))

            res_x.append(round(x[i0] + frac * (x[i1] - x[i0]), 5))
            res_y.append(round(y[i0] + frac * (y[i1] - y[i0]), 5))
        return res_x, res_y

    @classmethod
    def detect_corners(cls, xs, ys):
        n = len(xs)
        curv = []
        step = 5
        for i in range(n):
            i_prev = (i - step) % n
            i_next = (i + step) % n
            ax = xs[i] - xs[i_prev]
            ay = ys[i] - ys[i_prev]
            bx = xs[i_next] - xs[i]
            by = ys[i_next] - ys[i]
            dot = ax * bx + ay * by
            det = ax * by - ay * bx
            angle = math.atan2(det, dot)
            curv.append(abs(angle))

        corners = []
        c_num = 1
        window = 20
        for i in range(0, n, 10):
            val = curv[i]
            if val > 0.35:
                is_max = True
                for w in range(-window, window + 1):
                    if curv[(i + w) % n] > val:
                        is_max = False
                        break
                if is_max:
                    corners.append({'number': str(c_num), 'index': i})
                    c_num += 1
                    if c_num > 24:
                        break
        return corners


class F1Core:
    TEAM_COLORS = {
        'red bull': '#3671c6', 'ferrari': '#e80020', 'mercedes': '#27f4d2',
        'mclaren': '#ff8000', 'aston martin': '#229971', 'alpine': '#0093cc',
        'williams': '#64c4ff', 'haas': '#b6babd', 'rb': '#6692ff',
        'racing bulls': '#6692ff', 'kick sauber': '#52e252', 'sauber': '#52e252',
        'alfa romeo': '#c92d4b', 'alphatauri': '#5e8faa', 'racing point': '#f596c8',
        'renault': '#fff500', 'toro rosso': '#469bff', 'force india': '#f596c8',
        'lotus': '#e0a922', 'brawn': '#b8eb44', 'toyota': '#e10600',
        'bmw': '#ffffff', 'benetton': '#0099cc', 'jordan': '#ffcc00',
        'minardi': '#000000', 'tyrrell': '#1b3b6f', 'brabham': '#0b2b5c'
    }

    @classmethod
    def resolve_color(cls, team_name):
        low = team_name.lower()
        for k, col in cls.TEAM_COLORS.items():
            if k in low:
                return col
        return '#aaaaaa'

    @classmethod
    def get_schedule(cls, year):
        cache_file = os.path.join(CACHE_DIR, 'sched_{}.json'.format(year))
        if os.path.exists(cache_file):
            try:
                with open(cache_file, 'r') as f:
                    return json.load(f)
            except Exception:
                pass

        url = 'https://api.jolpi.ca/ergast/f1/{}.json'.format(year)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'F1PitWall/4.0'})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                races = data.get('MRData', {}).get('RaceTable', {}).get('Races', [])
                parsed = []
                for r in races:
                    parsed.append({
                        'round': int(r.get('round', 1)),
                        'raceName': r.get('raceName', 'Grand Prix'),
                        'circuitName': r.get('Circuit', {}).get('circuitName', 'Circuit'),
                        'circuitId': r.get('Circuit', {}).get('circuitId', ''),
                        'date': r.get('date', ''),
                        'time': r.get('time', '14:00:00Z'),
                        'FirstPractice': r.get('FirstPractice'),
                        'SecondPractice': r.get('SecondPractice'),
                        'ThirdPractice': r.get('ThirdPractice'),
                        'Qualifying': r.get('Qualifying'),
                        'Sprint': r.get('Sprint'),
                        'SprintQualifying': r.get('SprintQualifying') or r.get('SprintShootout')
                    })
                with open(cache_file, 'w') as f:
                    json.dump(parsed, f)
                return parsed
        except Exception:
            return [{'round': 1, 'raceName': 'Season Round 1', 'circuitName': 'Circuit', 'date': str(year)+'-03-15'}]

    @classmethod
    def load_session(cls, year, rnd, session_type):
        endpoint = 'results.json'
        if session_type == 'Q':
            endpoint = 'qualifying.json'
        elif session_type in ('S', 'SQ'):
            endpoint = 'sprint.json'

        url = 'https://api.jolpi.ca/ergast/f1/{}/{}/{}'.format(year, rnd, endpoint)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'F1PitWall/4.0'})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                race_table = data.get('MRData', {}).get('RaceTable', {}).get('Races', [])
                if not race_table:
                    return None
                race_info = race_table[0]
                total_laps = int(race_info.get('Results', [{}])[0].get('laps', 55) if race_info.get('Results') else 55)
                entries = race_info.get('Results', []) or race_info.get('QualifyingResults', []) or race_info.get('SprintResults', [])

                # Fetch Pit Stops if Race
                pit_dict = {}
                if session_type in ('R', 'S'):
                    try:
                        pit_url = 'https://api.jolpi.ca/ergast/f1/{}/{}/pitstops.json?limit=100'.format(year, rnd)
                        pit_req = urllib.request.Request(pit_url, headers={'User-Agent': 'F1PitWall/4.0'})
                        with urllib.request.urlopen(pit_req, timeout=4) as p_resp:
                            p_data = json.loads(p_resp.read().decode('utf-8'))
                            stops = p_data.get('MRData', {}).get('RaceTable', {}).get('Races', [{}])[0].get('PitStops', [])
                            for st in stops:
                                d_id = st.get('driverId')
                                if d_id not in pit_dict:
                                    pit_dict[d_id] = []
                                pit_dict[d_id].append({
                                    'lap': int(st.get('lap', 1)),
                                    'duration': st.get('duration', '22.0')
                                })
                    except Exception:
                        pass

                driver_list = []
                for item in entries:
                    d_info = item.get('Driver', {})
                    c_info = item.get('Constructor', {})
                    driver_id = d_info.get('driverId', '')
                    code = d_info.get('code') or d_info.get('familyName', 'DRV')[:3].upper()

                    # Exact Grid & Finish positions
                    raw_grid = item.get('grid', '0')
                    grid_pos = int(raw_grid) if raw_grid and str(raw_grid).isdigit() and int(raw_grid) > 0 else int(item.get('position', 20))
                    finish_pos = int(item.get('position', 20))
                    status = item.get('status', 'Finished')
                    laps_done = int(item.get('laps', total_laps))
                    total_laps = max(total_laps, laps_done)

                    # Determine Tyres used
                    pits = pit_dict.get(driver_id, [])
                    stints = ['M', 'H']
                    if len(pits) >= 2:
                        stints = ['S', 'M', 'H']

                    driver_list.append({
                        'code': code,
                        'number': d_info.get('permanentNumber', item.get('number', '0')),
                        'fullName': '{} {}'.format(d_info.get('givenName', ''), d_info.get('familyName', '')),
                        'team': c_info.get('name', 'Formula 1 Team'),
                        'color': cls.resolve_color(c_info.get('name', '')),
                        'grid': grid_pos,
                        'finishPos': finish_pos,
                        'status': status,
                        'laps': laps_done,
                        'pitStops': pits,
                        'stints': stints,
                        'time': item.get('Time', {}).get('time', '+0.000')
                    })

                # Sort by Starting Grid for authentic Lap 1 race launch
                driver_list.sort(key=lambda x: x['grid'])

                return {
                    'circuitName': race_info.get('circuitName') or race_info.get('Circuit', {}).get('circuitName', 'Grand Prix Circuit'),
                    'totalLaps': max(total_laps, 50),
                    'drivers': driver_list
                }
        except Exception:
            return None


@app.route('/')
def route_index():
    return Response(INDEX_HTML, mimetype='text/html')

@app.route('/api/schedule')
def route_schedule():
    year = int(request.args.get('year', 2024))
    return jsonify(F1Core.get_schedule(year))

@app.route('/api/circuit')
def route_circuit():
    circuit_name = request.args.get('name', 'Las Vegas Strip Street Circuit')
    year = int(request.args.get('year', 2024))
    key = CircuitEngine.get_mv_key(circuit_name)
    if key:
        track_data = CircuitEngine.fetch_multiviewer_circuit(key, year)
        if track_data:
            return jsonify(track_data)
    geo_data = CircuitEngine.fetch_geojson_circuit(circuit_name)
    if geo_data:
        return jsonify(geo_data)

    pts = 800
    xs = [round(math.cos(i * 2.0 * math.pi / pts) * 0.8, 5) for i in range(pts)]
    ys = [round(math.sin(i * 2.0 * math.pi / pts) * 0.5, 5) for i in range(pts)]
    return jsonify({'x': xs, 'y': ys, 'corners': [{'number': '1', 'index': 0}, {'number': '2', 'index': 400}]})

@app.route('/api/session')
def route_session():
    year = int(request.args.get('year', 2024))
    rnd = int(request.args.get('round', 22))
    stype = request.args.get('session', 'R').upper()

    data = F1Core.load_session(year, rnd, stype)
    if not data:
        return jsonify({'error': 'Session data not available yet'}), 404

    gc.collect()
    return jsonify(data)

@app.route('/healthz')
def route_health():
    return 'OK', 200


INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
  <title>F1 Official Pit Wall - Authentic Replay & Live Suite</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Orbitron:wght@600;800;900&family=Titillium+Web:wght@400;600;700;900&family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet">
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; user-select: none; }
    html, body {
      width: 100%;
      height: 100%;
      background: #08080c;
      color: #e2e2ec;
      font-family: 'Titillium Web', sans-serif;
      overflow: hidden;
      display: flex;
      flex-direction: column;
    }
    .header {
      height: 48px;
      background: #0e0e15;
      border-bottom: 1px solid #1f1f2c;
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0 16px;
      z-index: 50;
      flex-shrink: 0;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .brand-logo {
      height: 20px;
      fill: #e10600;
    }
    .brand-title {
      font-family: 'Orbitron', sans-serif;
      font-size: 14px;
      font-weight: 900;
      letter-spacing: 1.5px;
      color: #ffffff;
    }
    .brand-sub {
      font-size: 10px;
      color: #727288;
      letter-spacing: 0.5px;
      text-transform: uppercase;
    }
    .controls-top {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    select, .btn {
      height: 30px;
      background: #14141f;
      border: 1px solid #28283a;
      color: #d0d0e0;
      font-family: 'Orbitron', sans-serif;
      font-size: 11px;
      font-weight: 700;
      padding: 0 10px;
      border-radius: 4px;
      outline: none;
      cursor: pointer;
      transition: all 0.15s ease;
    }
    select:hover, .btn:hover {
      border-color: #4a4a62;
      background: #1a1a29;
    }
    .btn-red {
      background: #e10600;
      border-color: #ff2a24;
      color: #fff;
    }
    .btn-red:hover { background: #ff1812; }
    .btn-live-pulse {
      background: #e10600 !important;
      border-color: #ff4444 !important;
      color: #ffffff !important;
      animation: livePulse 1.6s infinite alternate;
    }
    @keyframes livePulse {
      0% { box-shadow: 0 0 4px rgba(225, 6, 0, 0.4); }
      100% { box-shadow: 0 0 14px rgba(225, 6, 0, 0.95); }
    }
    .workspace {
      display: flex;
      flex: 1;
      min-height: 0;
      position: relative;
    }
    .tower {
      width: 320px;
      background: #0b0b11;
      border-right: 1px solid #1a1a26;
      display: flex;
      flex-direction: column;
      flex-shrink: 0;
      z-index: 10;
    }
    .tower-header {
      height: 36px;
      background: #12121a;
      border-bottom: 1px solid #1e1e2d;
      display: grid;
      grid-template-columns: 28px 4px 44px 34px 1fr 50px;
      align-items: center;
      padding: 0 8px;
      font-family: 'Orbitron', sans-serif;
      font-size: 9px;
      font-weight: 700;
      color: #6a6a80;
      letter-spacing: 0.5px;
    }
    .tower-body {
      flex: 1;
      overflow-y: auto;
      scrollbar-width: thin;
      scrollbar-color: #262638 #0b0b11;
    }
    .tower-row {
      height: 32px;
      display: grid;
      grid-template-columns: 28px 4px 44px 34px 1fr 50px;
      align-items: center;
      padding: 0 8px;
      border-bottom: 1px solid #13131c;
      font-family: 'Orbitron', sans-serif;
      font-size: 11px;
      cursor: pointer;
      transition: background 0.1s;
    }
    .tower-row:hover { background: #161622; }
    .tower-row.selected { background: #1c1c2e; border-left: 2px solid #e10600; }
    .pos-num { font-weight: 900; color: #88889c; text-align: center; }
    .team-bar { width: 4px; height: 16px; border-radius: 2px; }
    .drv-code { font-weight: 900; color: #ffffff; letter-spacing: 0.5px; }
    .tyre-ring {
      width: 17px;
      height: 17px;
      border-radius: 50%;
      border: 2px solid #fff;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 8px;
      font-weight: 900;
      margin: 0 auto;
    }
    .tyre-S { border-color: #e10600; color: #e10600; }
    .tyre-M { border-color: #ffd600; color: #ffd600; }
    .tyre-H { border-color: #ffffff; color: #ffffff; }
    .tyre-I { border-color: #39b54a; color: #39b54a; }
    .tyre-W { border-color: #0072bc; color: #0072bc; }
    .gap-txt {
      font-size: 10px;
      color: #9999ac;
      font-family: 'JetBrains Mono', monospace;
      text-align: right;
    }
    .interval-txt {
      font-size: 9px;
      color: #ff9900;
      font-family: 'JetBrains Mono', monospace;
      text-align: right;
    }
    .map-viewport {
      flex: 1;
      position: relative;
      background: #08080c;
      overflow: hidden;
    }
    #mapCanvas {
      width: 100%;
      height: 100%;
      display: block;
    }
    .hud-top-left {
      position: absolute;
      top: 14px;
      left: 14px;
      background: rgba(12, 12, 18, 0.9);
      border: 1px solid #232334;
      padding: 8px 14px;
      border-radius: 6px;
      backdrop-filter: blur(8px);
      pointer-events: none;
    }
    .lap-counter {
      font-family: 'Orbitron', sans-serif;
      font-size: 19px;
      font-weight: 900;
      color: #fff;
      letter-spacing: 1px;
    }
    .session-badge {
      font-size: 10px;
      font-weight: 700;
      color: #e10600;
      letter-spacing: 1.5px;
      margin-top: 2px;
      text-transform: uppercase;
    }
    .map-toolbar {
      position: absolute;
      bottom: 14px;
      right: 14px;
      display: flex;
      gap: 6px;
      background: rgba(12, 12, 18, 0.88);
      border: 1px solid #232334;
      padding: 5px;
      border-radius: 6px;
      backdrop-filter: blur(8px);
    }
    .tool-btn {
      height: 26px;
      background: #151522;
      border: 1px solid #28283a;
      color: #bbb;
      font-size: 10px;
      font-weight: 700;
      padding: 0 8px;
      border-radius: 3px;
      cursor: pointer;
    }
    .tool-btn.active { background: #e10600; border-color: #ff3b36; color: #fff; }
    .telem-panel {
      width: 290px;
      background: #0b0b11;
      border-left: 1px solid #1a1a26;
      display: flex;
      flex-direction: column;
      flex-shrink: 0;
      padding: 10px;
      gap: 10px;
    }
    .driver-card {
      background: #111119;
      border: 1px solid #212130;
      border-radius: 6px;
      padding: 10px;
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .card-num {
      font-family: 'Orbitron', sans-serif;
      font-size: 24px;
      font-weight: 900;
      color: #fff;
      line-height: 1;
    }
    .card-details { flex: 1; }
    .card-name { font-size: 13px; font-weight: 900; color: #fff; letter-spacing: 0.5px; }
    .card-team { font-size: 10px; color: #88889c; text-transform: uppercase; }
    .rev-lights {
      height: 14px;
      display: grid;
      grid-template-columns: repeat(15, 1fr);
      gap: 2px;
      background: #050508;
      padding: 2px;
      border-radius: 3px;
      border: 1px solid #1f1f2e;
    }
    .led { background: #1a1a24; border-radius: 1px; transition: background 0.05s; }
    .led.green.on { background: #00e054; box-shadow: 0 0 5px #00e054; }
    .led.red.on { background: #e10600; box-shadow: 0 0 5px #e10600; }
    .led.blue.on { background: #8000ff; box-shadow: 0 0 5px #8000ff; }
    .tele-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 6px;
    }
    .tele-box {
      background: #111119;
      border: 1px solid #20202e;
      border-radius: 5px;
      padding: 6px 8px;
    }
    .tele-label { font-size: 9px; font-weight: 700; color: #727288; letter-spacing: 0.5px; }
    .tele-val {
      font-family: 'Orbitron', sans-serif;
      font-size: 15px;
      font-weight: 900;
      color: #fff;
      margin-top: 2px;
    }
    .scope-box {
      flex: 1;
      background: #09090e;
      border: 1px solid #1c1c2a;
      border-radius: 6px;
      padding: 6px;
      display: flex;
      flex-direction: column;
      position: relative;
    }
    #scopeCanvas { width: 100%; height: 100%; display: block; }
    .timeline-bar {
      height: 48px;
      background: #0e0e15;
      border-top: 1px solid #1f1f2c;
      display: flex;
      align-items: center;
      padding: 0 16px;
      gap: 12px;
      z-index: 50;
      flex-shrink: 0;
    }
    .scrubber {
      flex: 1;
      -webkit-appearance: none;
      height: 5px;
      background: #232332;
      border-radius: 3px;
      outline: none;
      cursor: pointer;
    }
    .scrubber::-webkit-slider-thumb {
      -webkit-appearance: none;
      width: 14px;
      height: 14px;
      border-radius: 50%;
      background: #e10600;
      border: 2px solid #fff;
      cursor: pointer;
      box-shadow: 0 0 6px #e10600;
    }
    .time-readout {
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
      color: #9da0b5;
      min-width: 95px;
      text-align: right;
    }

    .mob-tab-bar {
      display: none;
      height: 40px;
      background: #0b0b10;
      border-top: 1px solid #23232f;
      grid-template-columns: 1fr 1fr 1fr;
      z-index: 40;
      flex-shrink: 0;
    }
    .mob-tab-btn {
      background: transparent;
      border: none;
      border-right: 1px solid #1a1a24;
      color: #8b8b9e;
      font-family: 'Orbitron', sans-serif;
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.8px;
      cursor: pointer;
      transition: 0.15s;
    }
    .mob-tab-btn:last-child { border-right: none; }
    .mob-tab-btn.active {
      color: #ffffff;
      background: rgba(225, 6, 0, 0.16);
      box-shadow: inset 0 -3px 0 #e10600;
    }

    @media (max-width: 960px) {
      body { height: 100dvh; overflow: hidden; }
      .header {
        height: auto;
        padding: 6px 8px;
        flex-direction: column;
        align-items: stretch;
        gap: 6px;
      }
      .brand { justify-content: space-between; }
      .brand-title { font-size: 12px; }
      .brand-sub { font-size: 8px; }
      .controls-top {
        display: flex;
        overflow-x: auto;
        gap: 5px;
        padding-bottom: 2px;
        scrollbar-width: none;
      }
      .controls-top::-webkit-scrollbar { display: none; }
      select, .btn {
        height: 30px;
        padding: 0 8px;
        font-size: 11px;
        flex-shrink: 0;
      }
      #gpSel { max-width: 140px; }
      #sessionSel { max-width: 120px; }

      .workspace {
        display: flex;
        flex-direction: column;
        flex: 1;
        min-height: 0;
        overflow: hidden;
      }
      .map-viewport {
        order: 1;
        flex: 0 0 45%;
        min-height: 190px;
        width: 100%;
      }
      .tower {
        order: 2;
        flex: 1;
        width: 100%;
        min-height: 0;
        border-right: none;
        border-top: 1px solid #23232f;
      }
      .telem-panel {
        order: 3;
        flex: 1;
        width: 100%;
        min-height: 0;
        border-left: none;
        border-top: 1px solid #23232f;
        overflow-y: auto;
      }

      body.mob-mode-tower .telem-panel { display: none !important; }
      body.mob-mode-telem .tower { display: none !important; }
      body.mob-mode-map .tower,
      body.mob-mode-map .telem-panel { display: none !important; }
      body.mob-mode-map .map-viewport { flex: 1 1 100%; }

      .hud-top-left { top: 8px; left: 8px; padding: 6px 10px; border-radius: 6px; }
      .lap-counter { font-size: 15px; }
      .session-badge { font-size: 9px; margin-top: 1px; }
      .map-toolbar { bottom: 8px; right: 8px; gap: 4px; }
      .tool-btn { padding: 5px 8px; font-size: 9px; }
      .mob-tab-bar { display: grid; }
      .timeline-bar { height: 44px; padding: 0 8px; gap: 6px; }
      .time-readout { font-size: 10px; min-width: 82px; }
      .scrubber::-webkit-slider-thumb { width: 20px; height: 20px; }
    }

    #liveSessionModal {
      display: none;
      position: fixed;
      top: 50%;
      left: 50%;
      transform: translate(-50%, -50%);
      background: #0d0d14;
      border: 1px solid #e10600;
      box-shadow: 0 0 35px rgba(225, 6, 0, 0.45), 0 0 100px rgba(0,0,0,0.9);
      z-index: 99999;
      padding: 24px;
      border-radius: 8px;
      color: #fff;
      font-family: 'Orbitron', sans-serif;
      text-align: center;
      width: 90%;
      max-width: 520px;
      backdrop-filter: blur(10px);
    }
    .session-pill-box {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      justify-content: center;
      margin: 14px 0;
    }
    .sess-pill {
      padding: 5px 9px;
      font-size: 10px;
      background: #151520;
      border: 1px solid #29293a;
      border-radius: 4px;
      color: #8b8b9e;
    }
    .sess-pill.active {
      background: #e10600;
      border-color: #ff3333;
      color: #fff;
      font-weight: 900;
    }
    .cd-digits {
      font-size: 26px;
      font-weight: 900;
      color: #ff1801;
      letter-spacing: 2px;
      margin: 10px 0;
      font-variant-numeric: tabular-nums;
    }
  </style>
</head>
<body class="mob-mode-tower">

  <header class="header">
    <div class="brand">
      <svg class="brand-logo" viewBox="0 0 100 24">
        <path d="M0 24 L20 0 L55 0 L40 24 Z M60 0 L45 24 L60 24 L75 0 Z M65 0 L80 0 L70 16 L88 16 L90 0 L100 0 L82 24 L50 24 Z"/>
      </svg>
      <div>
        <div class="brand-title">PIT WALL TELEMETRY</div>
        <div class="brand-sub">AUTHENTIC RACE REPLAY & LIVE SUITE</div>
      </div>
    </div>
    <div class="controls-top">
      <select id="yearSel"></select>
      <select id="gpSel"></select>
      <select id="sessionSel">
        <option value="R">RACE (R)</option>
        <option value="Q">QUALIFYING (Q)</option>
        <option value="S">SPRINT (S)</option>
        <option value="SQ">SPRINT QUALI (SQ)</option>
        <option value="FP1">PRACTICE 1 (FP1)</option>
        <option value="FP2">PRACTICE 2 (FP2)</option>
        <option value="FP3">PRACTICE 3 (FP3)</option>
      </select>
      <button class="btn btn-red" id="btnLoad">LOAD DATA</button>
      <button class="btn btn-live-pulse" id="btnPitWallLive">LIVE PIT WALL</button>
    </div>
  </header>

  <div class="workspace">
    <!-- TIMING TOWER -->
    <div class="tower">
      <div class="tower-header">
        <div>POS</div>
        <div></div>
        <div>DRV</div>
        <div style="text-align:center;">TYRE</div>
        <div style="text-align:right;">GAP</div>
        <div style="text-align:right;">INT</div>
      </div>
      <div class="tower-body" id="towerBody"></div>
    </div>

    <!-- TRACK MAP -->
    <div class="map-viewport">
      <canvas id="mapCanvas"></canvas>
      <div class="hud-top-left">
        <div class="lap-counter" id="lapDisplay">LAP 1 / 50</div>
        <div class="session-badge" id="hudSession">AUTHENTIC REPLAY</div>
      </div>
      <div class="map-toolbar">
        <button class="tool-btn active" id="btnFollow">FOLLOW CAR</button>
        <button class="tool-btn active" id="btnTrails">TRAILS</button>
        <button class="tool-btn" id="btnResetView">RESET VIEW</button>
      </div>
    </div>

    <!-- TELEMETRY HUD -->
    <div class="telem-panel">
      <div class="driver-card">
        <div class="card-num" id="cardNum">63</div>
        <div class="card-details">
          <div class="card-name" id="cardName">GEORGE RUSSELL</div>
          <div class="card-team" id="cardTeam">MERCEDES</div>
        </div>
      </div>

      <div>
        <div class="rev-lights" id="revLights">
          <div class="led green"></div><div class="led green"></div><div class="led green"></div><div class="led green"></div><div class="led green"></div>
          <div class="led red"></div><div class="led red"></div><div class="led red"></div><div class="led red"></div><div class="led red"></div>
          <div class="led blue"></div><div class="led blue"></div><div class="led blue"></div><div class="led blue"></div><div class="led blue"></div>
        </div>
      </div>

      <div class="tele-grid">
        <div class="tele-box"><div class="tele-label">SPEED</div><div class="tele-val" id="valSpeed">0 <span style="font-size:10px;color:#888;">KM/H</span></div></div>
        <div class="tele-box"><div class="tele-label">GEAR</div><div class="tele-val" id="valGear">N</div></div>
        <div class="tele-box"><div class="tele-label">THROTTLE</div><div class="tele-val" id="valThrottle" style="color:#00ff66;">0%</div></div>
        <div class="tele-box"><div class="tele-label">BRAKE</div><div class="tele-val" id="valBrake" style="color:#e10600;">0%</div></div>
        <div class="tele-box"><div class="tele-label">ENGINE RPM</div><div class="tele-val" id="valRPM">0</div></div>
        <div class="tele-box"><div class="tele-label">DRS</div><div class="tele-val" id="valDRS" style="color:#888;">OFF</div></div>
      </div>

      <div class="scope-box">
        <div style="font-size:10px;font-weight:700;color:#727288;letter-spacing:1px;margin-bottom:4px;">TELEMETRY OSCILLOSCOPE</div>
        <canvas id="scopeCanvas"></canvas>
      </div>
    </div>
  </div>

  <!-- MOBILE TABS -->
  <div class="mob-tab-bar" id="mobTabBar">
    <button class="mob-tab-btn active" onclick="setMobMode('tower', this)">TIMING TOWER</button>
    <button class="mob-tab-btn" onclick="setMobMode('telem', this)">TELEMETRY HUD</button>
    <button class="mob-tab-btn" onclick="setMobMode('map', this)">FULL CIRCUIT</button>
  </div>

  <!-- PLAYBACK CONTROLS -->
  <div class="timeline-bar">
    <button class="btn" id="btnPlay" style="width:34px;padding:0;text-align:center;">▶</button>
    <input type="range" class="scrubber" id="timeScrubber" min="0" max="5000" value="0">
    <div class="time-readout" id="timeReadout">00:00.000</div>
    <select id="speedSel" style="width:70px;">
      <option value="1">1x</option>
      <option value="2" selected>2x</option>
      <option value="5">5x</option>
      <option value="10">10x</option>
    </select>
  </div>

  <!-- TIMETABLE & LIVE STREAM MODAL -->
  <div id="liveSessionModal">
    <div style="font-size: 11px; color: #8b8b9e; letter-spacing: 2px;">OFFICIAL FIA TIMETABLE</div>
    <div id="modalGpTitle" style="font-size: 16px; font-weight: 900; color: #ffffff; margin-top: 4px;">GRAND PRIX</div>
    <div id="modalSessTitle" style="font-size: 13px; color: #ff3333; margin-top: 2px; letter-spacing: 1px;">PRACTICE 1</div>
    <div class="session-pill-box" id="modalPillBox"></div>
    <div id="modalLocalTime" style="font-size: 11px; color: #a0a0b8; margin: 8px 0;">Local Time: --:--</div>
    <div class="cd-digits" id="modalCountdown">00d 00h 00m 00s</div>
    <div style="display: flex; gap: 8px; justify-content: center; margin-top: 16px;">
      <button class="btn btn-live-pulse" id="btnLaunchLive" onclick="startOpenF1LiveStream()" style="font-size: 11px; padding: 0 14px;">CONNECT LIVE STREAM</button>
      <button class="btn" onclick="document.getElementById('liveSessionModal').style.display='none'" style="font-size: 11px;">CLOSE</button>
    </div>
  </div>

  <script>
    const S = {
      year: 2024,
      round: 22,
      session: 'R',
      playing: false,
      speed: 2,
      curTime: 0,
      lapTimeBase: 90,
      maxTime: 4500,
      totalLaps: 50,
      drivers: [],
      track: null,
      trackProfile: [],
      selectedDriver: null,
      follow: true,
      trails: true,
      trailsData: {}
    };

    const cam = { x: 0, y: 0, zoom: 1, dragging: false, lx: 0, ly: 0 };
    window.fullRaceSchedule = {};

    const mapCanvas = document.getElementById('mapCanvas');
    const mapCtx = mapCanvas.getContext('2d');
    const scopeCanvas = document.getElementById('scopeCanvas');
    const scopeCtx = scopeCanvas.getContext('2d');
    const scrubber = document.getElementById('timeScrubber');
    const timeReadout = document.getElementById('timeReadout');
    const lapDisplay = document.getElementById('lapDisplay');
    const towerBody = document.getElementById('towerBody');
    const ySel = document.getElementById('yearSel');
    const gpSel = document.getElementById('gpSel');

    for (let y = 2026; y >= 1950; y--) {
      const opt = document.createElement('option');
      opt.value = y;
      opt.textContent = y;
      if (y === 2024) opt.selected = true;
      ySel.appendChild(opt);
    }

    window.setMobMode = function(mode, btn) {
      document.body.classList.remove('mob-mode-tower', 'mob-mode-telem', 'mob-mode-map');
      document.body.classList.add('mob-mode-' + mode);
      document.querySelectorAll('.mob-tab-btn').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      setTimeout(resizeAll, 50);
    };

    function resizeAll() {
      mapCanvas.width = mapCanvas.parentElement.clientWidth * window.devicePixelRatio;
      mapCanvas.height = mapCanvas.parentElement.clientHeight * window.devicePixelRatio;
      scopeCanvas.width = scopeCanvas.parentElement.clientWidth * window.devicePixelRatio;
      scopeCanvas.height = scopeCanvas.parentElement.clientHeight * window.devicePixelRatio;
    }
    window.addEventListener('resize', resizeAll);
    window.addEventListener('orientationchange', () => setTimeout(resizeAll, 150));

    async function loadSchedule(year, autoSelectRound) {
      gpSel.innerHTML = '<option>Loading Schedule...</option>';
      try {
        const res = await fetch('/api/schedule?year=' + year);
        const data = await res.json();
        gpSel.innerHTML = '';
        data.forEach(ev => {
          window.fullRaceSchedule[String(ev.round)] = {
            name: ev.raceName,
            date: ev.date,
            time: ev.time || '14:00:00Z',
            fp1: ev.FirstPractice,
            fp2: ev.SecondPractice,
            fp3: ev.ThirdPractice,
            quali: ev.Qualifying,
            sprint: ev.Sprint,
            sq: ev.SprintQualifying
          };
          const opt = document.createElement('option');
          opt.value = ev.round;
          opt.dataset.circuit = ev.circuitName;
          opt.textContent = 'R' + ev.round + ': ' + ev.raceName;
          if (autoSelectRound && Number(ev.round) === Number(autoSelectRound)) {
            opt.selected = true;
          }
          gpSel.appendChild(opt);
        });
      } catch (e) {
        gpSel.innerHTML = '<option value="22">R22: Las Vegas Grand Prix</option>';
      }
    }

    function buildPhysicsProfile(xs, ys) {
      const n = xs.length;
      const prof = [];
      for (let i = 0; i < n; i++) {
        const i0 = (i - 4 + n) % n;
        const i1 = (i + 4) % n;
        const ax = xs[i] - xs[i0], ay = ys[i] - ys[i0];
        const bx = xs[i1] - xs[i], by = ys[i1] - ys[i];
        const dot = ax * bx + ay * by;
        const det = ax * by - ay * bx;
        const curv = Math.abs(Math.atan2(det, dot));

        const baseSpd = Math.max(80, 342 - curv * 195);
        const gear = baseSpd < 95 ? 2 : baseSpd < 140 ? 3 : baseSpd < 185 ? 4 : baseSpd < 235 ? 5 : baseSpd < 280 ? 6 : baseSpd < 315 ? 7 : 8;
        const rpm = Math.floor(9800 + (baseSpd % 40) * 110);
        const throttle = curv > 0.45 ? 12 : curv > 0.25 ? 55 : 100;
        const brake = curv > 0.45 ? 92 : curv > 0.25 ? 40 : 0;
        const drs = (baseSpd > 295 && curv < 0.15);

        prof.push({ speed: Math.round(baseSpd), gear, rpm, throttle, brake, drs });
      }
      return prof;
    }

    async function loadSession() {
      const curOpt = gpSel.options[gpSel.selectedIndex];
      const circuitName = curOpt ? curOpt.dataset.circuit || 'Las Vegas' : 'Las Vegas';
      const year = ySel.value;
      const rnd = gpSel.value;
      const session = document.getElementById('sessionSel').value;

      document.getElementById('hudSession').textContent = session + ' REPLAY - ' + circuitName.toUpperCase();

      // 1. Fetch Track
      try {
        const cRes = await fetch('/api/circuit?name=' + encodeURIComponent(circuitName) + '&year=' + year);
        S.track = await cRes.json();
        S.trackProfile = buildPhysicsProfile(S.track.x, S.track.y);
      } catch (e) {
        console.error('Circuit fetch error', e);
      }

      // 2. Fetch Session Data with True Grid Positions
      try {
        const sRes = await fetch('/api/session?year=' + year + '&round=' + rnd + '&session=' + session);
        if (!sRes.ok) throw new Error('Session not found');
        const sData = await sRes.json();

        S.totalLaps = sData.totalLaps || 50;
        S.lapTimeBase = 90.0;
        S.maxTime = S.totalLaps * S.lapTimeBase;
        scrubber.max = S.maxTime;
        S.curTime = 0;

        S.drivers = sData.drivers.map((d, idx) => {
          const g = d.grid || (idx + 1);
          const f = d.finishPos || (idx + 1);
          return {
            ...d,
            grid: g,
            finishPos: f,
            tyre: (d.stints && d.stints[0]) ? d.stints[0] : (g % 2 === 0 ? 'M' : 'S')
          };
        });

        // Default select Grid 1 (or Grid 2)
        if (S.drivers.length > 0) {
          selectDriver(S.drivers[0].code);
        }
        resetView();
        updateRaceSimulation(0);
      } catch (err) {
        showWeekendModal(rnd, session);
      }
    }

    // Authentic Grid & Physics-Based Progression Engine
    function updateRaceSimulation(t) {
      if (!S.drivers || S.drivers.length === 0 || !S.track) return;
      const curLapFloat = t / S.lapTimeBase;
      const curLapInt = Math.max(1, Math.min(S.totalLaps, Math.floor(curLapFloat) + 1));
      lapDisplay.textContent = 'LAP ' + curLapInt + ' / ' + S.totalLaps;

      const raceProgress = Math.max(0, Math.min(1.0, t / S.maxTime));

      // Compute exact instantaneous track distance for every driver
      S.drivers.forEach(d => {
        if (t <= 0) {
          // Standing on the Official Starting Grid
          // Grid 1 is near start line, Grid 2 is staggered behind, etc.
          d.curDist = - (d.grid * 0.0055);
          d.currentPos = d.grid;
          d.isPit = false;
          d.isOut = false;
        } else {
          // Progression from Grid Position towards Finish Position
          // Higher placed cars complete distance faster
          const targetPos = (1.0 - raceProgress) * d.grid + raceProgress * d.finishPos;
          d.currentPos = Math.max(1, targetPos);

          const paceFactor = 1.0 - ((targetPos - 1) * 0.0028);
          d.curDist = (curLapFloat * paceFactor) - (d.grid * 0.002);

          // Check if driver completed race or retired early
          if (d.status !== 'Finished' && !d.status.startsWith('+')) {
            if (curLapInt >= d.laps) {
              d.isOut = true;
            }
          }

          // Check Pit Stops
          d.isPit = false;
          if (d.pitStops && d.pitStops.length > 0) {
            d.pitStops.forEach(ps => {
              if (Math.abs(curLapFloat - ps.lap) < 0.12) {
                d.isPit = true;
              }
            });
          }
        }
      });

      // Sort timing tower strictly by distance covered (or grid order at t=0)
      const ranked = [...S.drivers].sort((a, b) => {
        if (t <= 0) return a.grid - b.grid;
        if (a.isOut && !b.isOut) return 1;
        if (!a.isOut && b.isOut) return -1;
        return b.curDist - a.curDist;
      });

      // Render Timing Tower Rows
      towerBody.innerHTML = '';
      const leaderDist = ranked[0].curDist;
      ranked.forEach((d, idx) => {
        const row = document.createElement('div');
        row.className = 'tower-row' + (S.selectedDriver === d.code ? ' selected' : '');
        row.onclick = () => selectDriver(d.code);

        let gapStr = 'LEADER';
        let intStr = '--';

        if (d.isOut) {
          gapStr = 'OUT';
          intStr = d.status.toUpperCase();
        } else if (d.isPit) {
          gapStr = 'IN PIT';
          intStr = 'PIT';
        } else if (idx > 0) {
          const deltaSec = Math.max(0.05, (leaderDist - d.curDist) * S.lapTimeBase);
          gapStr = '+' + deltaSec.toFixed(3);
          const intSec = Math.max(0.04, (ranked[idx - 1].curDist - d.curDist) * S.lapTimeBase);
          intStr = '+' + intSec.toFixed(3);
        }

        row.innerHTML =
          '<div class="pos-num">' + (idx + 1) + '</div>' +
          '<div class="team-bar" style="background:' + d.color + '"></div>' +
          '<div class="drv-code">' + d.code + '</div>' +
          '<div><div class="tyre-ring tyre-' + d.tyre + '">' + d.tyre + '</div></div>' +
          '<div class="gap-txt" style="' + (d.isPit ? 'color:#ffd600;' : (d.isOut ? 'color:#e10600;' : '')) + '">' + gapStr + '</div>' +
          '<div class="interval-txt">' + intStr + '</div>';
        towerBody.appendChild(row);
      });
    }

    function selectDriver(code) {
      S.selectedDriver = code;
      const d = S.drivers.find(x => x.code === code);
      if (d) {
        document.getElementById('cardNum').textContent = d.number || '0';
        document.getElementById('cardName').textContent = d.fullName || d.code;
        document.getElementById('cardTeam').textContent = d.team;
        document.getElementById('cardTeam').style.color = d.color;
      }
    }

    function resetView() {
      cam.x = 0;
      cam.y = 0;
      cam.zoom = 1.0;
    }

    // Touch and Gesture Controls
    let touchStartDist = 0;
    let initialZoom = 1;
    let touchMoved = false;

    mapCanvas.addEventListener('touchstart', e => {
      if (e.touches.length === 1) {
        touchMoved = false;
        cam.dragging = true;
        cam.lx = e.touches[0].clientX;
        cam.ly = e.touches[0].clientY;
      } else if (e.touches.length === 2) {
        cam.dragging = false;
        touchStartDist = Math.hypot(
          e.touches[0].clientX - e.touches[1].clientX,
          e.touches[0].clientY - e.touches[1].clientY
        );
        initialZoom = cam.zoom;
      }
    }, { passive: true });

    mapCanvas.addEventListener('touchmove', e => {
      e.preventDefault();
      if (e.touches.length === 1 && cam.dragging) {
        const dx = e.touches[0].clientX - cam.lx;
        const dy = e.touches[0].clientY - cam.ly;
        if (Math.abs(dx) > 4 || Math.abs(dy) > 4) touchMoved = true;
        cam.x += dx * window.devicePixelRatio;
        cam.y += dy * window.devicePixelRatio;
        cam.lx = e.touches[0].clientX;
        cam.ly = e.touches[0].clientY;
      } else if (e.touches.length === 2 && touchStartDist > 0) {
        const dist = Math.hypot(
          e.touches[0].clientX - e.touches[1].clientX,
          e.touches[0].clientY - e.touches[1].clientY
        );
        cam.zoom = Math.max(0.4, Math.min(8.0, initialZoom * (dist / touchStartDist)));
      }
    }, { passive: false });

    mapCanvas.addEventListener('touchend', e => {
      cam.dragging = false;
      if (!touchMoved && e.changedTouches.length === 1) {
        const t = e.changedTouches[0];
        const rect = mapCanvas.getBoundingClientRect();
        checkDriverClick(
          (t.clientX - rect.left) * window.devicePixelRatio,
          (t.clientY - rect.top) * window.devicePixelRatio
        );
      }
    }, { passive: true });

    mapCanvas.addEventListener('mousedown', e => {
      cam.dragging = true;
      cam.lx = e.clientX;
      cam.ly = e.clientY;
    });
    window.addEventListener('mouseup', () => cam.dragging = false);
    mapCanvas.addEventListener('mousemove', e => {
      if (cam.dragging) {
        cam.x += (e.clientX - cam.lx) * window.devicePixelRatio;
        cam.y += (e.clientY - cam.ly) * window.devicePixelRatio;
        cam.lx = e.clientX;
        cam.ly = e.clientY;
      }
    });
    mapCanvas.addEventListener('wheel', e => {
      e.preventDefault();
      const zoomFactor = e.deltaY < 0 ? 1.15 : 0.87;
      cam.zoom = Math.max(0.4, Math.min(8.0, cam.zoom * zoomFactor));
    }, { passive: false });
    mapCanvas.addEventListener('click', e => {
      const rect = mapCanvas.getBoundingClientRect();
      checkDriverClick(
        (e.clientX - rect.left) * window.devicePixelRatio,
        (e.clientY - rect.top) * window.devicePixelRatio
      );
    });

    function checkDriverClick(mx, my) {
      if (!S.track || S.drivers.length === 0) return;
      const w = mapCanvas.width, h = mapCanvas.height;
      const cx = w / 2 + cam.x, cy = h / 2 + cam.y;
      const scale = Math.min(w, h) * 0.44 * cam.zoom;

      for (let d of S.drivers) {
        const trackNorm = ((d.curDist % 1.0) + 1.0) % 1.0;
        const trackIdx = Math.floor(trackNorm * (S.track.x.length - 1));
        const px = cx + S.track.x[trackIdx] * scale;
        const py = cy + S.track.y[trackIdx] * scale;
        if (Math.hypot(mx - px, my - py) < 18 * window.devicePixelRatio) {
          selectDriver(d.code);
          break;
        }
      }
    }

    const scopeData = { speed: [], throttle: [], brake: [] };
    function updateScope(spd, thr, brk) {
      scopeData.speed.push(spd);
      scopeData.throttle.push(thr);
      scopeData.brake.push(brk);
      if (scopeData.speed.length > 120) {
        scopeData.speed.shift();
        scopeData.throttle.shift();
        scopeData.brake.shift();
      }

      const w = scopeCanvas.width, h = scopeCanvas.height;
      scopeCtx.clearRect(0, 0, w, h);

      scopeCtx.strokeStyle = '#181824';
      scopeCtx.lineWidth = 1;
      scopeCtx.beginPath();
      for (let y = 0; y < h; y += 20) { scopeCtx.moveTo(0, y); scopeCtx.lineTo(w, y); }
      scopeCtx.stroke();

      function drawTrace(arr, maxVal, color) {
        if (arr.length < 2) return;
        scopeCtx.strokeStyle = color;
        scopeCtx.lineWidth = 1.5;
        scopeCtx.beginPath();
        const step = w / 120;
        for (let i = 0; i < arr.length; i++) {
          const x = i * step;
          const y = h - (arr[i] / maxVal) * (h - 6) - 3;
          if (i === 0) scopeCtx.moveTo(x, y); else scopeCtx.lineTo(x, y);
        }
        scopeCtx.stroke();
      }

      drawTrace(scopeData.speed, 360, '#ffffff');
      drawTrace(scopeData.throttle, 100, '#00ff66');
      drawTrace(scopeData.brake, 100, '#e10600');
    }

    // 60 FPS Canvas Render Loop
    function render() {
      const w = mapCanvas.width, h = mapCanvas.height;
      mapCtx.clearRect(0, 0, w, h);

      if (S.track && S.track.x && S.track.x.length > 0) {
        let cx = w / 2 + cam.x;
        let cy = h / 2 + cam.y;
        const scale = Math.min(w, h) * 0.44 * cam.zoom;

        // Follow Selected Car
        if (S.follow && S.selectedDriver) {
          const sDrv = S.drivers.find(d => d.code === S.selectedDriver);
          if (sDrv) {
            const trackNorm = ((sDrv.curDist % 1.0) + 1.0) % 1.0;
            const trackIdx = Math.floor(trackNorm * (S.track.x.length - 1));
            const targetX = -S.track.x[trackIdx] * scale;
            const targetY = -S.track.y[trackIdx] * scale;
            cam.x += (targetX - cam.x) * 0.08;
            cam.y += (targetY - cam.y) * 0.08;
            cx = w / 2 + cam.x;
            cy = h / 2 + cam.y;
          }
        }

        // Draw Circuit
        mapCtx.beginPath();
        mapCtx.strokeStyle = '#28283c';
        mapCtx.lineWidth = 11 * cam.zoom;
        mapCtx.lineCap = 'round';
        mapCtx.lineJoin = 'round';
        for (let i = 0; i < S.track.x.length; i++) {
          const px = cx + S.track.x[i] * scale;
          const py = cy + S.track.y[i] * scale;
          if (i === 0) mapCtx.moveTo(px, py); else mapCtx.lineTo(px, py);
        }
        mapCtx.closePath();
        mapCtx.stroke();

        mapCtx.beginPath();
        mapCtx.strokeStyle = '#101018';
        mapCtx.lineWidth = 6 * cam.zoom;
        for (let i = 0; i < S.track.x.length; i++) {
          const px = cx + S.track.x[i] * scale;
          const py = cy + S.track.y[i] * scale;
          if (i === 0) mapCtx.moveTo(px, py); else mapCtx.lineTo(px, py);
        }
        mapCtx.closePath();
        mapCtx.stroke();

        // Start / Finish Line
        const s0x = cx + S.track.x[0] * scale;
        const s0y = cy + S.track.y[0] * scale;
        mapCtx.save();
        mapCtx.fillStyle = '#ffffff';
        mapCtx.fillRect(s0x - 4, s0y - 4, 8, 8);
        mapCtx.restore();

        // Corners
        if (S.track.corners && cam.zoom > 0.8) {
          mapCtx.font = (9 * cam.zoom) + 'px Orbitron, sans-serif';
          mapCtx.fillStyle = '#6a6a82';
          mapCtx.textAlign = 'center';
          S.track.corners.forEach(cn => {
            const idx = cn.index % S.track.x.length;
            const px = cx + S.track.x[idx] * scale;
            const py = cy + S.track.y[idx] * scale;
            mapCtx.fillText(cn.number, px, py - 8);
          });
        }

        // Draw ALL Cars (Every car visible on grid!)
        S.drivers.forEach((d) => {
          if (d.isOut) return;

          const trackNorm = ((d.curDist % 1.0) + 1.0) % 1.0;
          const trackIdx = Math.floor(trackNorm * (S.track.x.length - 1));
          const px = cx + S.track.x[trackIdx] * scale;
          const py = cy + S.track.y[trackIdx] * scale;

          if (S.trails && S.curTime > 0) {
            if (!S.trailsData[d.code]) S.trailsData[d.code] = [];
            S.trailsData[d.code].push({ x: px, y: py });
            if (S.trailsData[d.code].length > 18) S.trailsData[d.code].shift();

            mapCtx.beginPath();
            mapCtx.strokeStyle = d.color;
            mapCtx.lineWidth = 2 * cam.zoom;
            for (let t = 0; t < S.trailsData[d.code].length; t++) {
              const pt = S.trailsData[d.code][t];
              if (t === 0) mapCtx.moveTo(pt.x, pt.y); else mapCtx.lineTo(pt.x, pt.y);
            }
            mapCtx.stroke();
          }

          const isSelected = (d.code === S.selectedDriver);
          const dotRadius = isSelected ? 6.5 : 4.4;

          mapCtx.beginPath();
          mapCtx.arc(px, py, dotRadius * (cam.zoom > 1.5 ? 1.2 : 1.0), 0, Math.PI * 2);
          mapCtx.fillStyle = d.color;
          mapCtx.fill();
          mapCtx.lineWidth = 1.5;
          mapCtx.strokeStyle = isSelected ? '#ffffff' : '#000000';
          mapCtx.stroke();

          // Acronym Tag
          if (isSelected || cam.zoom > 1.1) {
            mapCtx.font = 'bold ' + (10 * (isSelected ? 1.2 : 1.0)) + 'px Orbitron, sans-serif';
            mapCtx.fillStyle = isSelected ? '#ffffff' : '#bbbbcc';
            mapCtx.textAlign = 'center';
            mapCtx.fillText(d.code, px, py - (isSelected ? 10 : 8));
          }

          if (isSelected && S.trackProfile.length > 0) {
            const prof = S.trackProfile[trackIdx % S.trackProfile.length];
            document.getElementById('valSpeed').innerHTML = prof.speed + ' <span style="font-size:10px;color:#888;">KM/H</span>';
            document.getElementById('valGear').textContent = prof.gear;
            document.getElementById('valThrottle').textContent = prof.throttle + '%';
            document.getElementById('valBrake').textContent = prof.brake + '%';
            document.getElementById('valRPM').textContent = prof.rpm;
            document.getElementById('valDRS').textContent = prof.drs ? 'OPEN' : 'OFF';
            document.getElementById('valDRS').style.color = prof.drs ? '#00ff66' : '#888';

            const leds = document.querySelectorAll('.led');
            const activeCount = Math.floor((prof.rpm - 9000) / 450);
            leds.forEach((led, lIdx) => {
              if (lIdx < activeCount) led.classList.add('on');
              else led.classList.remove('on');
            });

            updateScope(prof.speed, prof.throttle, prof.brake);
          }
        });
      }

      if (S.playing) {
        S.curTime += (1 / 60) * S.speed;
        if (S.curTime > S.maxTime) S.curTime = 0;
        scrubber.value = S.curTime;
        updateTimeReadout();
        updateRaceSimulation(S.curTime);
      }

      requestAnimationFrame(render);
    }

    function updateTimeReadout() {
      const m = Math.floor(S.curTime / 60);
      const s = Math.floor(S.curTime % 60);
      const ms = Math.floor((S.curTime % 1) * 1000);
      timeReadout.textContent =
        String(m).padStart(2, '0') + ':' +
        String(s).padStart(2, '0') + '.' +
        String(ms).padStart(3, '0');
    }

    document.getElementById('btnPlay').onclick = function() {
      S.playing = !S.playing;
      this.textContent = S.playing ? '⏸' : '▶';
    };
    scrubber.oninput = function() {
      S.curTime = parseFloat(this.value);
      updateTimeReadout();
      updateRaceSimulation(S.curTime);
    };
    document.getElementById('speedSel').onchange = function() {
      S.speed = parseFloat(this.value);
    };
    document.getElementById('btnFollow').onclick = function() {
      S.follow = !S.follow;
      this.classList.toggle('active', S.follow);
    };
    document.getElementById('btnTrails').onclick = function() {
      S.trails = !S.trails;
      this.classList.toggle('active', S.trails);
    };
    document.getElementById('btnResetView').onclick = resetView;

    document.getElementById('btnLoad').onclick = loadSession;
    ySel.onchange = () => loadSchedule(ySel.value, null);

    // Timetable Modal for future sessions
    function showWeekendModal(rnd, sessCode) {
      const ev = window.fullRaceSchedule[String(rnd)];
      if (!ev) return;

      let target = null;
      let label = 'GRAND PRIX';

      if (sessCode === 'FP1' && ev.fp1) { target = ev.fp1; label = 'PRACTICE 1'; }
      else if (sessCode === 'FP2' && ev.fp2) { target = ev.fp2; label = 'PRACTICE 2'; }
      else if (sessCode === 'FP3' && ev.fp3) { target = ev.fp3; label = 'PRACTICE 3'; }
      else if (sessCode === 'Q' && ev.quali) { target = ev.quali; label = 'QUALIFYING'; }
      else if (sessCode === 'S' && ev.sprint) { target = ev.sprint; label = 'SPRINT RACE'; }
      else if (sessCode === 'SQ' && ev.sq) { target = ev.sq; label = 'SPRINT QUALI'; }
      else { target = { date: ev.date, time: ev.time }; label = 'GRAND PRIX'; }

      if (!target || !target.date) return;
      const timeStr = target.time || '14:00:00Z';
      const iso = target.date + 'T' + (timeStr.endsWith('Z') ? timeStr : timeStr + 'Z');
      const dateObj = new Date(iso);

      document.getElementById('modalGpTitle').textContent = (ev.name || 'GRAND PRIX').toUpperCase();
      document.getElementById('modalSessTitle').textContent = label;

      const pillBox = document.getElementById('modalPillBox');
      pillBox.innerHTML = '';
      const list = [
        { id: 'FP1', name: 'FP1', obj: ev.fp1 },
        { id: 'FP2', name: 'FP2', obj: ev.fp2 },
        { id: 'FP3', name: 'FP3', obj: ev.fp3 },
        { id: 'SQ', name: 'SQ', obj: ev.sq },
        { id: 'S', name: 'SPRINT', obj: ev.sprint },
        { id: 'Q', name: 'QUALI', obj: ev.quali },
        { id: 'R', name: 'RACE', obj: { date: ev.date, time: ev.time } }
      ];

      list.forEach(item => {
        if (item.obj && item.obj.date) {
          const pill = document.createElement('span');
          pill.className = 'sess-pill' + (item.id === sessCode ? ' active' : '');
          pill.textContent = item.name;
          pillBox.appendChild(pill);
        }
      });

      const localTime = dateObj.toLocaleString(undefined, {
        weekday: 'short', month: 'short', day: 'numeric',
        hour: '2-digit', minute: '2-digit', timeZoneName: 'short'
      });
      document.getElementById('modalLocalTime').textContent = 'Scheduled: ' + localTime;

      function updateTimer() {
        const diff = dateObj.getTime() - Date.now();
        if (diff <= 0 && diff > -7200000) {
          document.getElementById('modalCountdown').textContent = 'SESSION IN PROGRESS';
          document.getElementById('modalCountdown').style.color = '#00ff66';
          return;
        } else if (diff <= -7200000) {
          document.getElementById('modalCountdown').textContent = 'SESSION COMPLETED';
          document.getElementById('modalCountdown').style.color = '#888899';
          return;
        }
        const sec = Math.floor(diff / 1000);
        const d = Math.floor(sec / 86400);
        const h = Math.floor((sec % 86400) / 3600);
        const m = Math.floor((sec % 3600) / 60);
        const s = sec % 60;
        document.getElementById('modalCountdown').textContent =
          (d > 0 ? d + 'd ' : '') +
          String(h).padStart(2, '0') + 'h ' +
          String(m).padStart(2, '0') + 'm ' +
          String(s).padStart(2, '0') + 's';
      }
      updateTimer();
      setInterval(updateTimer, 1000);
      document.getElementById('liveSessionModal').style.display = 'block';
    }

    // OpenF1 Real-Time Integration
    window.startOpenF1LiveStream = async function() {
      document.getElementById('liveSessionModal').style.display = 'none';
      const hudBadge = document.getElementById('hudSession');
      hudBadge.textContent = 'CONNECTING TO OPENF1 LIVE STREAM...';
      hudBadge.style.color = '#ffaa00';

      try {
        const sessRes = await fetch('https://api.openf1.org/v1/sessions?session_key=latest');
        const sessions = await sessRes.json();
        if (!sessions || sessions.length === 0) {
          alert('No live session currently transmitting on OpenF1.');
          return;
        }
        const curSess = sessions[sessions.length - 1];
        const key = curSess.session_key;

        hudBadge.textContent = 'LIVE: ' + curSess.session_name.toUpperCase() + ' - ' + curSess.circuit_short_name.toUpperCase();
        hudBadge.style.color = '#00ff66';

        const dRes = await fetch('https://api.openf1.org/v1/drivers?session_key=' + key);
        const drivers = await dRes.json();
        const dMap = {};
        drivers.forEach(d => {
          dMap[d.driver_number] = {
            code: d.name_acronym || ('#' + d.driver_number),
            color: d.team_colour ? ('#' + d.team_colour) : '#ffffff',
            team: d.team_name,
            num: d.driver_number
          };
        });

        const cRes = await fetch('/api/circuit?name=' + encodeURIComponent(curSess.circuit_short_name) + '&year=' + curSess.year);
        S.track = await cRes.json();
        S.trackProfile = buildPhysicsProfile(S.track.x, S.track.y);

        setInterval(async () => {
          try {
            const posRes = await fetch('https://api.openf1.org/v1/position?session_key=' + key);
            const positions = await posRes.json();
            if (!positions || positions.length === 0) return;

            const latestPos = {};
            positions.forEach(p => { latestPos[p.driver_number] = p.position; });

            const ranked = Object.keys(latestPos).map(num => ({
              num: num,
              pos: latestPos[num],
              driver: dMap[num] ? dMap[num].code : ('#' + num),
              color: dMap[num] ? dMap[num].color : '#888',
              team: dMap[num] ? dMap[num].team : 'Formula 1',
              compound: 'S',
              gap: 'LIVE'
            })).sort((a,b) => a.pos - b.pos);

            towerBody.innerHTML = '';
            ranked.forEach(r => {
              const row = document.createElement('div');
              row.className = 'tower-row' + (S.selectedDriver === r.driver ? ' selected' : '');
              row.onclick = () => selectDriver(r.driver);
              row.innerHTML =
                '<div class="pos-num">' + r.pos + '</div>' +
                '<div class="team-bar" style="background:' + r.color + '"></div>' +
                '<div class="drv-code">' + r.driver + '</div>' +
                '<div><div class="tyre-ring tyre-S">S</div></div>' +
                '<div class="gap-txt" style="color:#00ff66;">LIVE</div>' +
                '<div class="interval-txt">--</div>';
              towerBody.appendChild(row);
            });
          } catch (e) {
            console.warn('OpenF1 tick error', e);
          }
        }, 4000);

      } catch (err) {
        alert('Could not connect to live stream: ' + err.message);
      }
    };

    document.getElementById('btnPitWallLive').onclick = () => window.startOpenF1LiveStream();

    // Initialize Default with 2024 Las Vegas Grand Prix (Russell Pole & Win)
    window.onload = async () => {
      resizeAll();
      await loadSchedule(2024, 22);
      await loadSession();
      requestAnimationFrame(render);
    };
  </script>
</body>
</html>
"""

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
