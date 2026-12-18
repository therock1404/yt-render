"""Channel backgrounds. Store resolved settings with each scene plan for resume."""
import hashlib

# Name, preferred camera move, hue, saturation, contrast, brightness, speed range.
PRESETS = (
    ('Amber memories', 'zoom_in', 5, .94, 1.03, .018, 90, 99),
    ('Mint window', 'pan_left', -4, .96, .97, .028, 95, 104),
    ('Rose dusk', 'zoom_out', -7, 1.06, 1.02, -.012, 92, 101),
    ('Blue mystery', 'pan_right', -9, .83, 1.12, -.035, 98, 110),
    ('Golden turn', 'zoom_in', 7, 1.09, 1.08, .012, 103, 115),
    ('Soft morning', 'still', 2, .90, .94, .04, 90, 97),
    ('Divided room', 'pan_left', -3, 1.03, 1.11, -.015, 100, 112),
    ('Midnight', 'still', -8, .78, 1.06, -.042, 90, 100),
    ('Earth tones', 'pan_right', 6, .88, 1.05, -.005, 96, 107),
    ('Open air', 'zoom_out', -2, 1.04, .98, .035, 97, 105),
    ('Confession', 'zoom_in', -5, .91, 1.07, -.02, 92, 102),
    ('Cold cinema', 'pan_right', -6, .86, 1.09, -.01, 101, 111),
    ('Vintage home', 'still', 8, .77, .95, .02, 91, 99),
    ('First light', 'zoom_out', 4, 1.08, .96, .045, 94, 104),
    ('Suspense', 'pan_left', -6, .92, 1.13, -.03, 102, 114),
    ('Quiet blue', 'still', -4, .72, .97, -.018, 90, 96),
    ('Sunset', 'pan_left', 9, 1.04, 1.04, .008, 93, 102),
    ('Natural depth', 'pan_right', 1, .99, 1.02, .006, 98, 106),
    ('High drama', 'zoom_in', -2, 1.11, 1.14, -.022, 105, 115),
    ('Split light', 'zoom_out', -8, .97, 1.08, .015, 95, 109),
)


def profile(context):
    if not context.get('shared_batch'):
        return None
    slot = int(context['channel']) - 1
    source = context['source_id']
    name, motion, hue, sat, contrast, brightness, low, high = PRESETS[slot % len(PRESETS)]
    return dict(name=name, seed=f"v1:{slot}:{source}", motion=motion, hue=hue,
                saturation=sat, contrast=contrast, brightness=brightness, speed=[low, high])


def affinity(context, uri):
    # Rotate preferred channels per source and clip, without depending on worker order.
    key = f"{context['source_id']}:{uri}".encode()
    owner = int.from_bytes(hashlib.sha256(key).digest()[:4], 'big') % len(PRESETS)
    return owner == (int(context['channel']) - 1) % len(PRESETS)


def variation(style, rng):
    motion = rng.choice([style['motion']] * 6 + ['still', 'zoom_in', 'zoom_out', 'pan_left', 'pan_right'])
    flip = rng.random() < .25
    color = (f"eq=brightness={style['brightness'] + rng.uniform(-.01, .01):.3f}"
             f":contrast={style['contrast'] + rng.uniform(-.02, .02):.3f}"
             f":saturation={style['saturation'] + rng.uniform(-.035, .035):.3f},"
             f"hue=h={style['hue'] + rng.uniform(-1, 1):.2f}")
    return flip, motion, color, f"{style['name']} / {motion}"
