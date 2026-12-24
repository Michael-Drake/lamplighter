"""Drift: lights fall slowly down the tree and pile up at the bottom (drift), or start on the tree's
crown as leaves and fall into drifts (leaf_drift). Both use the camera map. They are simulations, not
loops: generators, which are streamed and never saved on a string (streams.STREAM_ONLY)."""
import bisect
import math
import random

from lamplighter.engine.named_colors import LEAVES, WHITE
from lamplighter.engine.trees import FPS, clamp, tree_coords


def drift(tree, seconds=600, sky_top=(0, 0, 26), sky_bottom=(0, 10, 48), flake_cols=(WHITE,), pile_col=None,
          every=2.0, fall=(15, 20), cap=(0.10, 0.22), sigma=0.07, seed=101, pile_level=0.85, stick=1.0, skip=0):
    """Single flakes fall slowly from the top; each lands on the lowest dark bulb near where it falls and
    stays lit, so a pile builds up from the bottom. The pile's height is capped, and the cap varies gently
    round the tree, which makes drifts. Where the pile is at its cap, flakes settle on it and soften away.
    It never clears, and snow keeps falling once it is full.

    seconds: how long it runs, None for ever. every: seconds between flakes. fall: (low, high) seconds
    a flake takes top to bottom. cap: (low, high) height of the drifts, as a share of the tree. sigma: how
    soft a flake is. stick: the share of landing flakes that join the pile (the rest soften away).
    pile_level: the pile's brightness, as a share of its color.
    skip: the first frame wanted. Frames before it are simulated but not drawn or given, so a tree part
    filled is quick to show; the frames after it are the same with or without."""
    co = tree_coords(tree)
    F = int(FPS * seconds) if seconds else None
    rng = random.Random(seed)
    pile_col = pile_col or flake_cols[0]
    ys = [c[1] for c in co]
    y0, y1 = min(ys), max(ys)
    hn = [(y - y0) / (y1 - y0) for y in ys]               # 0 bottom .. 1 top
    pos = [(c[2], c[3], c[4]) for c in co]
    ang = [c[0] for c in co]

    def adist(p, q):
        return abs((p - q + math.pi) % (2 * math.pi) - math.pi)

    # cap height round the tree: two gentle waves of angle + a constant
    p1, p2 = rng.uniform(0, 6.283), rng.uniform(0, 6.283)

    def cap_at(a):
        v = 0.5 + 0.3 * math.sin(a + p1) + 0.2 * math.sin(2 * a + p2)    # 0..1
        return cap[0] + (cap[1] - cap[0]) * max(0.0, min(1.0, v))

    sky = [tuple(b + (t - b) * hn[i] for b, t in zip(sky_bottom, sky_top)) for i in range(tree.leds)]
    # per angle bin: the bulbs a flake falling there can land on (near in angle, under the cap), lowest first
    B = 72
    bins = []
    for k in range(B):
        a = -math.pi + (k + 0.5) * 2 * math.pi / B
        bins.append(sorted((i for i in range(tree.leds) if adist(ang[i], a) < 0.6 and hn[i] <= cap_at(ang[i])),
                           key=lambda i: (hn[i], adist(ang[i], a))))

    def abin(a):
        return int(((a + math.pi) % (2 * math.pi)) / (2 * math.pi) * B) % B

    # tree radius by height, and bulbs sorted by height for quick drawing
    rad = []
    for k in range(101):
        near = [math.hypot(pos[i][0], pos[i][2]) for i in range(tree.leds) if abs(hn[i] - k / 100) < 0.06] or [0.5]
        rad.append(sum(near) / len(near))
    order = sorted(range(tree.leds), key=lambda i: pos[i][1])
    oy = [pos[i][1] for i in order]
    reach = 3 * sigma / 2                                  # a flake's distance counts double up and down
    snow = {}            # bulb -> frame it landed
    flakes = []          # [angle0, height, speed, sway phase, color, life, rest height or None]
    next_spawn = 0.0
    f = -1
    while F is None or f + 1 < F:
        f += 1
        t = f / FPS
        while t >= next_spawn:
            flakes.append([rng.uniform(-math.pi, math.pi), 1.03, rng.uniform(1.0 / fall[1], 1.0 / fall[0]),
                           rng.uniform(0, 6.283), rng.choice(flake_cols), 1.0, None])
            next_spawn += rng.uniform(0.6, 1.4) * every
        cols = list(sky)
        keep = []
        for fl in flakes:
            a0, h, vy, ph, col, life, rest = fl
            a = a0 + 0.35 * math.sin(ph + t * 0.6)                    # gentle sway
            if rest is None:
                h -= vy / FPS
                tgt = next((i for i in bins[abin(a)] if i not in snow), None)
                if tgt is not None and h <= hn[tgt] + 0.01:
                    if stick >= 1 or rng.random() < stick:
                        snow[tgt] = f                                  # landed: this bulb joins the pile
                        continue
                    fl[6] = rest = h                                   # did not stick: settle and soften away
                if tgt is None:                                        # capped here: settle on the drift
                    top = max((hn[i] for i in snow if adist(ang[i], a) < 0.45), default=0.0)
                    if h <= top + 0.015:
                        fl[6] = rest = h
            if rest is not None:
                life -= 1.0 / (FPS * 0.8)                              # soften away over 0.8 s
                fl[5] = life
                if life <= 0:
                    continue
            fl[1] = h
            keep.append(fl)
            if f < skip:
                continue
            hc = max(0.0, min(1.0, h))
            r = rad[int(hc * 100)]
            px, pz = r * math.cos(a), r * math.sin(a)
            py = y0 + h * (y1 - y0)
            for j in range(bisect.bisect_left(oy, py - reach), bisect.bisect_right(oy, py + reach)):
                i = order[j]
                d2 = (pos[i][0] - px) ** 2 + (2 * (pos[i][1] - py)) ** 2 + (pos[i][2] - pz) ** 2
                if d2 < 9 * sigma * sigma:
                    w = math.exp(-d2 / (2 * sigma * sigma)) * life
                    cols[i] = tuple(c + (k - c) * w for c, k in zip(cols[i], col))
        flakes = keep
        if f < skip:
            continue
        for i, f0 in snow.items():
            g = min(1.0, (f - f0) / (FPS * 0.6))                       # glow in over 0.6 s
            cols[i] = tuple(c + (k * pile_level - c) * g for c, k in zip(cols[i], pile_col))
        yield b"".join(clamp(c) for c in cols)


def leaf_drift(tree, seconds=None, crown=0.72, release_min=35.0, fall=(18, 28), sway=0.9, sky=((0, 0, 26), (0, 10, 48)),
               leaf_level=0.9, land=3, sky2=None, sky2_share=0.35, pile_level=0.9, cap=(0.10, 0.24), sigma=0.08, seed=211):
    """The top of the tree begins full of leaves. One, two or three neighbors at a time let go, flutter
    down with a wide sway and land on the lowest open bulb near where they fall. Over `release_min`
    minutes the crown empties and every leaf ends up in drifts at the bottom, keeping its color. It never
    clears.

    seconds: how long it runs, None for ever. crown: the height (0-1) the leaves begin above. fall:
    (low, high) seconds a leaf takes to fall. land: bulbs a landed leaf covers. sky: one color, or its
    (top, bottom) colors; sky2: a second sky mixed in on `sky2_share` of the bulbs. leaf_level and
    pile_level: the brightness of a leaf on the tree or in the air, and in the pile. cap: as drift()'s."""
    co = tree_coords(tree)
    F = int(FPS * seconds) if seconds else None
    rng = random.Random(seed)
    ys = [c[1] for c in co]
    y0, y1 = min(ys), max(ys)
    hn = [(y - y0) / (y1 - y0) for y in ys]               # 0 bottom .. 1 top
    pos = [(c[2], c[3], c[4]) for c in co]
    ang = [c[0] for c in co]

    def adist(p, q):
        return abs((p - q + math.pi) % (2 * math.pi) - math.pi)

    top = [i for i in range(tree.leds) if hn[i] >= crown]
    if isinstance(sky[0], (tuple, list)):                # a (top, bottom) gradient
        skyb = [tuple(b + (t - b) * hn[i] for b, t in zip(sky[1], sky[0])) for i in range(tree.leds)]
    else:
        skyb = [sky] * tree.leds
    if sky2:                                             # a second color mixed in, bulb by bulb
        mixr = random.Random(seed + 5)
        for i in range(tree.leds):
            if mixr.random() < sky2_share:
                skyb[i] = tuple(b + (t - b) * hn[i] for b, t in zip(sky2[1], sky2[0]))
    color = {i: rng.choice(LEAVES) for i in top}
    # drift caps round the tree; raise them until the pile can hold every leaf with some room to spare
    p1, p2 = rng.uniform(0, 6.283), rng.uniform(0, 6.283)
    scale = 0.4                                          # start small, so the drift packs tight at the bottom
    while True:
        def cap_at(a, s=scale):
            v = 0.5 + 0.3 * math.sin(a + p1) + 0.2 * math.sin(2 * a + p2)
            return s * (cap[0] + (cap[1] - cap[0]) * max(0.0, min(1.0, v)))
        room = [i for i in range(tree.leds) if hn[i] <= cap_at(ang[i])]
        if len(room) >= 1.03 * land * len(top) or scale > 3:
            break
        scale *= 1.04
    B = 72
    bins = []
    for k in range(B):
        a = -math.pi + (k + 0.5) * 2 * math.pi / B
        bins.append(sorted((i for i in room if adist(ang[i], a) < 0.6), key=lambda i: (round(hn[i] / 0.04), adist(ang[i], a))))

    def abin(a):
        return int(((a + math.pi) % (2 * math.pi)) / (2 * math.pi) * B) % B

    floor = []
    for k in range(B):
        aa = -math.pi + (k + 0.5) * 2 * math.pi / B
        floor.append(min((hn[i] for i in range(tree.leds) if adist(ang[i], aa) < 0.3), default=0.0) + 0.01)
    rad = []
    for k in range(101):
        near = [math.hypot(pos[i][0], pos[i][2]) for i in range(tree.leds) if abs(hn[i] - k / 100) < 0.06] or [0.5]
        rad.append(sum(near) / len(near))
    order = sorted(range(tree.leds), key=lambda i: pos[i][1])
    oy = [pos[i][1] for i in order]
    reach = 3 * sigma / 2
    # release plan: groups of 1-3 neighboring leaves, spread over release_min with uneven gaps
    left = set(top)
    groups = []
    while left:
        i = rng.choice(sorted(left))
        near = sorted(left - {i}, key=lambda j: sum((pos[i][k] - pos[j][k]) ** 2 for k in range(3)))
        g = [i] + near[:rng.choice((0, 1, 1, 2))]
        left -= set(g)
        groups.append(g)
    gaps = [rng.uniform(0.4, 1.6) for _ in groups]
    span = release_min * 60 - 20
    t_rel, plan = 20.0, []
    for g, gp in zip(groups, gaps):
        for k, i in enumerate(g):
            plan.append((t_rel + 0.6 * k + rng.uniform(0, 0.4), i))
        t_rel += gp * span / sum(gaps)
    plan.sort()
    ph_top = {i: rng.uniform(0, 6.283) for i in top}
    on_tree = set(top)
    pile = {}            # bulb -> (frame landed, color)
    leaves = []          # [angle0, height, speed, phase, color, target]
    nxt = 0
    f = -1
    while F is None or f + 1 < F:
        f += 1
        t = f / FPS
        while nxt < len(plan) and plan[nxt][0] <= t:
            i = plan[nxt][1]
            nxt += 1
            on_tree.discard(i)
            leaves.append([ang[i], hn[i], rng.uniform(1.0 / fall[1], 1.0 / fall[0]) * (hn[i] / 0.85),
                           rng.uniform(0, 6.283), color[i], None])
        cols = list(skyb)
        for i in on_tree:                                        # leaves still up top, rustling a little
            k = leaf_level * (0.82 + 0.18 * math.sin(ph_top[i] + t * 0.7))
            cols[i] = tuple(v * k for v in color[i])
        for i, (f0, c, e) in pile.items():
            gl = min(1.0, (f - f0) / (FPS * 0.8))
            cols[i] = tuple(s + (v * pile_level * e - s) * gl for s, v in zip(cols[i], c))
        keep = []
        for lf in leaves:
            a0, h, vy, ph, col, _ = lf
            a = a0 + sway * math.sin(ph + t * 0.45)                    # wide sway round the tree
            h -= vy * (1 + 0.6 * math.sin(2 * (ph + t * 0.45))) / FPS   # flutter: speeds up and slows down
            hc = max(0.0, min(1.0, h))
            r = rad[int(hc * 100)]
            px, pz = r * math.cos(a), r * math.sin(a)
            py = y0 + h * (y1 - y0)
            # A leaf has no target: it drifts until it touches the pile under it, or the bottom, then
            # settles into the lowest open bulb beside where it touched.
            H = y1 - y0
            touch = h <= floor[abin(a)] or (h <= cap_at(a) and any(        # only the bottom of the tree holds leaves
                (pos[i][0] - px) ** 2 + (pos[i][2] - pz) ** 2 < (0.07 * H) ** 2 and 0 <= py - pos[i][1] < 0.05 * H
                for i in pile))
            if touch:
                free = [i for i in range(tree.leds) if i not in pile and i not in on_tree]
                d = {i: sum((pos[i][k] - q) ** 2 for k, q in enumerate((px, py, pz))) for i in free}
                close = [i for i in free if d[i] < (0.09 * H) ** 2]
                first = min(close, key=lambda i: hn[i]) if close else min(free, key=d.get, default=None)
                if first is None:
                    continue
                for _ in range(2):                                     # roll downhill: a lower open bulb close by
                    lower = [i for i in free if hn[i] < hn[first] - 0.005 and
                             sum((pos[i][k] - pos[first][k]) ** 2 for k in range(3)) < (0.11 * H) ** 2]
                    if not lower:
                        break
                    first = min(lower, key=lambda i: sum((pos[i][k] - pos[first][k]) ** 2 for k in range(3)))
                dd = {i: sum((pos[i][k] - pos[first][k]) ** 2 for k in range(3)) for i in free if i != first}
                beside = sorted((i for i in dd if dd[i] < (0.12 * H) ** 2), key=lambda i: hn[i])   # edges sit low too
                spot = [first] + (beside + sorted((i for i in dd if i not in beside), key=dd.get))[:land - 1]
                for k, i in enumerate(spot):
                    pile[i] = (f, col, 1.0 if k == 0 else 0.6)         # settles right here, soft at the edges
                continue
            lf[1] = h
            keep.append(lf)
            for j in range(bisect.bisect_left(oy, py - reach), bisect.bisect_right(oy, py + reach)):
                i = order[j]
                d2 = (pos[i][0] - px) ** 2 + (2 * (pos[i][1] - py)) ** 2 + (pos[i][2] - pz) ** 2
                if d2 < 9 * sigma * sigma:
                    w = math.exp(-d2 / (2 * sigma * sigma))
                    cols[i] = tuple(c + (k * leaf_level - c) * w for c, k in zip(cols[i], col))
        leaves = keep
        yield b"".join(clamp(c) for c in cols)
