#!/usr/bin/env python3
"""Write moonraker_components/orca_filament_ids.json: OrcaSlicer's brand presets, as spool_sync needs them to name a lane's preset.

  python3 tools/make_orca_filament_ids.py PROFILES
PROFILES is resources/profiles/OrcaFilamentLibrary in a checkout of OrcaSlicer's source, version 2.5.0 or newer (those
presets fit every printer). An installed OrcaSlicer packs them into one .opc file, which this does not read.
Run it again after an OrcaSlicer update that adds brands.
"""
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
OUT = os.path.join(ROOT, 'moonraker_components', 'orca_filament_ids.json')


def presets(folder):
    found = {}
    for base, _, files in os.walk(os.path.join(folder, 'filament')):
        for name in files:
            if name.endswith('.json'):
                with open(os.path.join(base, name), encoding='utf8') as f:
                    preset = json.load(f)
                found[preset['name']] = preset
    return found


def value(found, preset, key):
    while preset is not None:
        v = preset.get(key)
        if v:
            return v[0] if isinstance(v, list) else v
        preset = found.get(preset.get('inherits'))
    return ''


def table(folder):
    """{filament_id: [vendor, material, product]} of every preset a user can pick."""
    found = presets(folder)
    ids = {}
    for name, preset in found.items():
        if preset.get('instantiation') != 'true':
            continue
        fid = value(found, preset, 'filament_id')
        if fid:
            ids[fid] = [value(found, preset, 'filament_vendor'), value(found, preset, 'filament_type'),
                        name.split(' @')[0].strip()]
    return ids


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    ids = table(sys.argv[1])
    # before 2.5.0 the ids were other ones, and Orca would not find them
    if not any(i.startswith('OF') and not i.startswith(('OFL', 'OGF')) for i in ids):
        sys.exit('these profiles are from an OrcaSlicer older than 2.5.0')
    with open(OUT, 'w', encoding='utf8', newline='\n') as f:
        f.write('{\n' + ',\n'.join(f'{json.dumps(i)}: {json.dumps(ids[i], ensure_ascii=False)}' for i in sorted(ids)) + '\n}\n')
    print(f'{len(ids)} presets written to {OUT}')
