#!/usr/bin/env python3
"""Rendered frames -> media/guides/<clip>.mp4 + .jpg, with the labels drawn on, and media/guides/guides.json.

uv run --no-project --with pillow python tools/explainers/encode.py [clip...]
"""
import glob, json, os, subprocess, sys
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
OUT = os.path.join(ROOT, 'media', 'guides')
FPS = 15
COLOUR = {'good': (22, 122, 62), 'bad': (176, 36, 28), 'info': (28, 34, 40), '': (28, 34, 40)}
FONT = next(f for f in ('C:/Windows/Fonts/seguisb.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf') if os.path.exists(f))
font = ImageFont.truetype(FONT, 44)      # the touchscreen shows the picture at about a third of this size
POSTER = {'overview': .1, 'sensors': .36, 'motors': .12, 'homing': .2, 'level': .42, 'bed_clear': .2, 'z_offset': .5, 'belts': .25,
          'belt_tighten': .3, 'shaper': .85, 'vibration_baseline': .25, 'vibration': .4, 'limits': .35, 'pid_bed': .4, 'pid_hotend': .4,
          'clean_nozzle': .5, 'tap': .3, 'selector': .62, 'servo': .7, 'outlet_tube': .5, 'outlet_tube_back': .5, 'outlet_cut': .45,
          'lane_empty': .3, 'lane_insert': .55, 'wheels_out': .5, 'wheels_in': .5, 'spool_tangle': .25, 'selector_blocked': .62,
          'new_spool': .45, 'extruder_tube': .6, 'extruder_insert': .5, 'extruder_mark': .68, 'gates': .4, 'cables': .55,
          'stuck_extruder': .7, 'feeder_current': .4, 'selector_speed': .4, 'mmu_speed': .4}


def wrap(text, width):
    lines, line = [], ''
    for w in text.split():
        if line and (font.getlength(line + ' ' + w) > width or (line.endswith(':') and font.getlength(text) > width)):
            lines.append(line)
            line = w
        else:
            line = (line + ' ' + w).strip()
    return lines + [line]


def label(d, size, text, x, y, kind, width):
    lines = wrap(text, width - (110 if kind in ('good', 'bad') else 56))
    mark = 48 if kind in ('good', 'bad') else 0
    w, h = max(font.getlength(l) for l in lines) + 44 + mark, 54 * len(lines) + 16
    cx = min(size[0] - w / 2 - 10, max(w / 2 + 10, x * size[0]))
    y0 = min(size[1] - h - 10, max(10, y * size[1] - 33))
    x0 = cx - w / 2
    d.rounded_rectangle((x0, y0, x0 + w, y0 + h), 18, fill=COLOUR[kind] + (232,))
    m = y0 + h / 2
    if kind == 'good':
        d.line((x0 + 20, m, x0 + 32, m + 13, x0 + 54, m - 14), fill='white', width=7, joint='curve')
    elif kind == 'bad':
        d.line((x0 + 22, m - 14, x0 + 50, m + 14), fill='white', width=7)
        d.line((x0 + 50, m - 14, x0 + 22, m + 14), fill='white', width=7)
    for i, l in enumerate(lines):
        d.text((x0 + 22 + mark + (w - 44 - mark) / 2, y0 + 8 + 54 * i + 25), l, font=font, fill='white', anchor='mm')


def draw(img, clip, t):
    img = img.convert('RGB')
    now = [l for l in clip['labels'] if l[0] <= t <= l[1]]
    if now:
        d = ImageDraw.Draw(img, 'RGBA')
        for a, b, text, x, y, kind in now:
            row = sorted(l[3] for l in now if abs(l[4] - y) < .1)
            width = img.width * (min(q - p for p, q in zip(row, row[1:])) if len(row) > 1 else .96)
            label(d, img.size, text, x, y, kind, width)
    return img


def encode(name, clip):
    files = sorted(glob.glob(os.path.join(ROOT, '.cache', 'frames', name, '*.png')))
    want = round(clip['seconds'] * FPS)
    if len(files) != want:
        raise SystemExit("%s: %d frames, expected %d. Render it first" % (name, len(files), want))
    size = Image.open(files[0]).size
    p = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % size, '-r', str(FPS), '-i', '-',
                          '-c:v', 'libx264', '-profile:v', 'main', '-preset', 'veryslow', '-crf', '25', '-g', '30', '-pix_fmt', 'yuv420p',
                          '-movflags', '+faststart', os.path.join(OUT, name + '.mp4')], stdin=subprocess.PIPE)
    poster = min(want - 1, int(POSTER.get(name, .8) * want))
    for i, f in enumerate(files):
        img = draw(Image.open(f), clip, i / want)
        p.stdin.write(img.tobytes())
        if i == poster:
            img.save(os.path.join(OUT, name + '.jpg'), quality=84, optimize=True)
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg failed on " + name)


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    clips = json.load(open(os.path.join(ROOT, '.cache', 'clips.json'), encoding='utf8'))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda n: encode(n, clips[n]), sys.argv[1:] or clips))
    with open(os.path.join(OUT, 'guides.json'), 'w', encoding='utf8', newline='\n') as f:
        json.dump({n: {k: c[k] for k in ('group', 'title', 'seconds', 'caption')} for n, c in clips.items()}, f, indent=1, ensure_ascii=False)
        f.write('\n')
    files = glob.glob(os.path.join(OUT, '*'))
    print("%d clips, %.1f MB" % (len(clips), sum(map(os.path.getsize, files)) / 1e6))
