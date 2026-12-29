# Render explainers.   blender -b --factory-startup -P tools/explainers/render.py -- [--frames N] [--size WxH] [--samples N] [--at t,t] clip...
# Frames go to .cache/frames/<clip>/0000.png; encode.py makes the videos.
import bpy, json, os, sys, time, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage

args = (sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
opt = {'frames': None, 'size': '960x600', 'samples': 48, 'at': None, 'out': os.path.join(stage.ROOT, '.cache', 'frames')}
names = []
while args:
    a = args.pop(0)
    if a == '--list':
        opt['list'] = True
    elif a.startswith('--'):
        opt[a[2:]] = args.pop(0)
    else:
        names.append(a)
import scenes
FPS = 15
opt['out'] = os.path.abspath(opt['out'])


def render(name):
    clip = scenes.CLIPS[name]
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    p = bpy.context.preferences.addons['cycles'].preferences
    p.compute_device_type = 'OPTIX'
    p.get_devices()
    for d in p.devices:
        d.use = d.type == 'OPTIX'
    c = sc.cycles
    c.device, c.samples, c.use_denoising, c.denoiser = 'GPU', int(opt['samples']), True, 'OPTIX'
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces, c.transparent_max_bounces = 6, 3, 3, 5, 12
    c.caustics_reflective = c.caustics_refractive = False
    c.use_adaptive_sampling, c.adaptive_threshold = True, .03
    sc.render.use_persistent_data = True
    sc.render.resolution_x, sc.render.resolution_y = [int(x) for x in opt['size'].split('x')]
    sc.render.film_transparent = False
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = 'AgX - Medium High Contrast'
    sc.view_settings.exposure = .25
    sc.render.image_settings.file_format = 'PNG'
    update = clip.build()
    n = int(opt['frames'] or round(clip.seconds * FPS))
    out = os.path.join(opt['out'], name)
    os.makedirs(out, exist_ok=True)
    times = [float(x) for x in opt['at'].split(',')] if opt['at'] else [i / n for i in range(n)]
    for f in os.listdir(out):
        if f.endswith('.png'):
            os.unlink(os.path.join(out, f))
    for i, t in enumerate(times):
        update(t)
        sc.render.filepath = os.path.join(out, '%04d.png' % i)
        bpy.ops.render.render(write_still=True)
    print('CLIP %s %d frames %.0f s' % (name, len(times), time.time() - t0), flush=True)


if opt.get('list'):
    with open(os.path.join(os.path.dirname(stage.KIT), 'clips.json'), 'w', encoding='utf8') as f:
        json.dump({n: {'group': g, 'title': title, 'seconds': scenes.CLIPS[n].seconds, 'caption': scenes.CLIPS[n].caption,
                       'labels': scenes.CLIPS[n].labels} for n, (g, title) in scenes.ORDER.items()}, f, indent=1)
    sys.exit(0)
failed = []
for name in names or list(scenes.CLIPS):
    try:
        render(name)
    except Exception:
        traceback.print_exc()
        failed.append(name)
if failed:
    print('FAILED Error:', *failed)
    sys.exit(1)
