"""Chase: lights running down the tree's spiral (camera map). chase() is one light, multi_chase() several, on
one color or a repeating pattern: loops of frames. chaser_over() draws them over any other look: a stream."""
import bisect
import itertools
import math
import random

from lamplighter.engine.named_colors import WHITE
from lamplighter.engine.streams import is_stream, stream_build
from lamplighter.engine.trees import FPS, clamp, top_down_path, tree_coords


def chase(tree, base, head, seconds=8.0, pause=1.0, tail=4):
    """One light runs down the tree on `base`, with a short fading tail, then restarts at the top."""
    path = top_down_path(tree)
    run = int(FPS * seconds)
    frames = []
    for f in range(run + int(FPS * pause)):
        cols = [base] * tree.leds
        pos = f * (len(path) - 1) / run
        if f < run + tail * run // len(path):
            for j, i in enumerate(path):
                d = pos - j
                if 0 <= d <= tail:
                    a = (1 - d / tail) ** 1.5 if d > 0.5 else 1.0
                    cols[i] = tuple(b + (h - b) * a for b, h in zip(base, head))
        frames.append(b"".join(clamp(c) for c in cols))
    return frames


def _round_the_axis(tree, path, band=0.05):
    """(angle, radius) of each bulb of `path` round the tree's axis at that bulb's height: the middle of the
    bulbs within `band` of its height. Measured round the local axis and not the middle of
    the whole tree, each lap goes evenly round, whatever the shape of the tree."""
    c = tree_coords(tree)
    out = []
    for i in path:
        y = c[i][1]
        near = [p for p in c if abs(p[1] - y) <= band]
        cx = sum(p[2] for p in near) / len(near)
        cz = sum(p[4] for p in near) / len(near)
        dx, dz = c[i][2] - cx, c[i][4] - cz
        out.append((math.atan2(dz, dx), math.hypot(dx, dz)))
    return out


def _laps_down(tree, path):
    """How many laps round the tree each bulb of `path` is from the top, never going back: its unwrapped
    angle from the camera map, smoothed over 11 bulbs. Where the string turns the other way round for most
    of a lap, that stretch is taken the short way forward to the same angle (where a light faces depends only
    on the angle within a lap). A short glitch in the map is stepped over. The laps rise nowhere slower than
    a third of the usual pace, so a light never jumps."""
    ang = [a for a, _ in _round_the_axis(tree, path)]
    u = [0.0]
    for a0, a1 in zip(ang, ang[1:]):
        u.append(u[-1] + (a1 - a0 + math.pi) % (2 * math.pi) - math.pi)
    if u[-1] < 0:
        u = [-x for x in u]
    u = [x / (2 * math.pi) for x in u]
    sm = [sum(u[max(0, i - 5):i + 6]) / len(u[max(0, i - 5):i + 6]) for i in range(len(u))]
    step = [y - x for x, y in zip(sm, sm[1:])]
    floor = sorted(step)[len(step) // 2] / 3
    i = 0
    while i < len(step):
        if step[i] >= floor:
            i += 1
            continue
        k = i
        while k < len(step) and step[k] < floor:
            k += 1
        n = k - i
        net = sum(step[i:k])
        if net < 0 and net % 1.0 <= 0.5:              # turned back most of a lap: the short way forward
            net %= 1.0
        net = max(net, floor * n)                    # a glitch or a slow stretch: just keep moving
        step[i:k] = [net / n] * n
        i = k
    out = [0.0]
    for d in step:
        out.append(out[-1] + d)
    return out


def _launches(laps, F, n0, only=False):
    """Launch frames (floats in [0, F)) for about n0 lights in a loop of F frames, a light turning
    `laps` laps top to bottom in F frames. Each light is nudged from even timing so that, as they all
    turn at the same rate, their angles round the tree sit on an even grid; the count is n0, or the
    nearest count to it whose nudges keep every gap at 80% of even or better (only: n0 and no other)."""
    w = laps / F                                     # laps per frame, every light
    best = None
    for n in [n0] if only else sorted(range(max(1, n0 - 2), n0 + 3), key=lambda n: (abs(n - n0), -n)):
        nom = [(j + 0.5) * F / n for j in range(n)]
        ph = [(w * t) % 1 for t in nom]
        order = sorted(range(n), key=lambda j: ph[j])
        plan = None
        for r in range(n):
            for ci in range(50):
                c = ci / (50 * n)
                st = [0.0] * n
                for k, j in enumerate(order):
                    g = (c + ((k + r) % n) / n) % 1
                    st[j] = nom[j] + ((g - ph[j] + 0.5) % 1 - 0.5) / w
                if min(st) < 0 or max(st) >= F:
                    continue
                srt = sorted(st)
                gap = min([y - x for x, y in zip(srt, srt[1:])] + [srt[0] + F - srt[-1]])
                # rounded, so that equal is equal: else the last digit, which differs from one computer to another, chooses
                key = (-round(gap, 6), round(max(abs(x - y) for x, y in zip(st, nom)), 6))
                if plan is None or key < plan[0]:
                    plan = (key, srt)
        if plan is None:
            continue
        if -plan[0][0] >= 0.8 * F / n:
            return plan[1]
        if best is None or -plan[0][0] * n > -best[0][0] * len(best[1]):
            best = plan
    return best[1] if best else [j * F / n0 for j in range(n0)]


# A plan says when each light of a loop launches and how fast it runs. The even plan launches the lights so
# that they stay spread round the tree, all at one pace (_launches). A loose plan makes the launches uneven and
# lets the paces wander, as long as the lights stay spread (_loose_plan).
LOOSE_LOOPS = 4          # a loose loop is this many trips long (or fewer, to stay within LOOSE_FRAMES_MAX)
LOOSE_FRAMES_MAX = 2400  # 120 s, the longest loop a look may have
LOOSE_SEED = 50          # fixed, so the loose plan is the same every time it is built
WANDER_SECONDS = 6.0     # about how long one speed swing of a pair of lights takes
VIEWS = 8                # the sides of the tree whose share of heads is kept steady
SAMPLE = 2               # the quick count looks at every SAMPLE-th frame
TRIES = 100              # uneven launch patterns tried on the quick count
SHORTLIST = 8            # of those, how many are counted again frame by frame
EASE = (1.0, 0.6, 0.35, 0.2, 0.1)   # shares of the asked looseness, tried in turn (then the even plan)
LOOSE_LIGHTS_MAX = 20    # with more lights a trip than this the plan stays even (the search grows as n^2)
SIDE_SWING = 4           # side_swing's default: a loose plan may not swing any side's count of heads more than
                         # this (or than the even plan swings it on that tree, if more)


def _laps_at(t, w, a, k, th):
    """Laps down a light has gone t frames after launch: w laps a frame, plus a wander of up to `a`
    laps either way (its speed swinging by a*k/w of w, k radians a frame, from phase th)."""
    if not a:
        return t * w
    return t * w + a * (math.sin(k * t + th) - math.sin(th))


def _swing(cnt):
    """(the most-swinging side's swing, all sides' swings added), from rows of per-side head counts."""
    r = [max(c[v] for c in cnt) - min(c[v] for c in cnt) for v in range(VIEWS)]
    return (max(r), sum(r))


def _loose_plan(F, w, M, n, scatter, vary, side_swing, pos_of, heads_of, face, only=False):
    """A loose loop. Lights launched on an even beat at one pace look like a wave going down the tree;
    this one breaks the beat and still keeps about as many lights on every side of the tree.
    Returns (P frames, [(launch frame, w, a, k, th)] for _laps_at, the share of `scatter` and `vary` used).
    `F`: frames a trip; `w`: laps a frame; `M`: whole laps a trip; `n`: launches a trip. `pos_of(u)`: where on
    the path (bulbs, a float) a light u laps from launch is, None once gone. `heads_of(positions)`: the bulbs
    that show as heads in a frame with lights there (each lit run's brightest). `face[i]`: the sides bulb i
    faces.

    The even plan keeps the sides even by launching the n lights so that their heads face n even directions,
    each light's next launch M laps later, facing the same way. Here too each direction keeps its light.
    What changes is when each direction's light goes, and how fast it runs:
    - Launch times (scatter): a direction may launch at any of the M moments a trip when its light faces
      that way. TRIES times, the n even launch times are each moved by up to scatter/2 of a gap (u,
      spread over [-1, 1] and shuffled) and matched, closest first, to those moments. The patterns whose
      sides swing least on a quick count (each head on its nearest bulb, every SAMPLE-th frame) are
      counted again frame by frame, and the steadiest wins.
    - Speeds (vary): directions go in pairs facing opposite ways, each pair on its own clock: the common
      pace plus a swing of up to `vary` of it, about every WANDER_SECONDS, a whole number of swings a loop
      (each pair its own), from its own phase. A pair stays opposite, so one of the two is seen from every
      side. At any moment the pairs run at different speeds, but drift against each other by only
      vary * w / k laps at most. (With a fixed speed for each light instead, the heads would lose their
      spread within a trip, and faster lights would run through slower ones.)
    - The sides come first. If the steadiest pattern still swings a side more than `side_swing` (or than the
      even plan does on this tree, if more), both settings are eased to the next EASE share and tried
      again; past the last, the plan is the even one. How much looseness a tree holds depends on its shape.
    - The loop is LOOSE_LOOPS trips (P frames), and the swings make each trip unlike the one before."""
    K = max(1, min(LOOSE_LOOPS, LOOSE_FRAMES_MAX // F))
    P = K * F
    gap = F / n
    phases = sorted((w * s) % 1 for s in _launches(M, F, n, only))   # the even plan's n directions, round the tree
    n = len(phases)
    groups = (n + 1) // 2                            # direction d pairs with d + groups (opposite, n even)
    last = len(face) - 1

    def attempt(scatter, vary):
        rng = random.Random(LOOSE_SEED)
        swings = max(1, round(P / (FPS * WANDER_SECONDS)))
        counts = [max(1, swings - groups // 2 + g) for g in range(groups)]
        rng.shuffle(counts)
        clocks = []
        for g in range(groups):
            k = 2 * math.pi * counts[g] / P
            clocks.append((vary * w / k, k, rng.uniform(0, 2 * math.pi)))

        def lights_of(d, q):                         # direction d launching on its q-th moment a trip
            a, k, th = clocks[d % groups]
            out = []
            for r in range(K):
                x = phases[d] + q + r * M            # it launches when its pair's clock reads x
                lo, hi = (x - a) / w - 1, (x + a) / w + 1
                for _ in range(50):
                    mid = (lo + hi) / 2
                    if w * mid + a * math.sin(k * mid + th) < x:
                        lo = mid
                    else:
                        hi = mid
                s0 = ((lo + hi) / 2) % P
                out.append((s0, w, a, k, k * s0 + th))
            return out

        where = {}

        def places(d, q):                            # per frame, where direction d's lights are
            if (d, q) not in where:
                per = [[] for _ in range(P)]
                for s0, wj, a, k, th in lights_of(d, q):
                    for f in range(P):
                        t = (f - s0) % P
                        while True:
                            pos = pos_of(_laps_at(t, wj, a, k, th))
                            if pos is None:
                                break
                            per[f].append(pos)
                            t += P
                where[(d, q)] = per
            return where[(d, q)]

        def quick(qs):
            cnt = [[0] * VIEWS for _ in range(0, P, SAMPLE)]
            for d, q in enumerate(qs):
                per = places(d, q)
                for row, f in zip(cnt, range(0, P, SAMPLE)):
                    for pos in per[f]:
                        if pos > -1:
                            for v in face[min(last, max(0, int(round(pos))))]:
                                row[v] += 1
            return _swing(cnt)

        def exact(qs):
            cnt = []
            for f in range(P):
                row = [0] * VIEWS
                for b in heads_of(sorted(p for d, q in enumerate(qs) for p in places(d, q)[f])):
                    for v in face[b]:
                        row[v] += 1
                cnt.append(row)
            return _swing(cnt)

        def snap(want):                              # wanted times -> each direction's moment q
            cand = []
            for x in want:
                for d in range(n):
                    q = int(round(w * x - phases[d])) % M
                    cand.append((abs(((phases[d] + q) / w - x + F / 2) % F - F / 2), x, d, q))
            qs, used = [None] * n, set()
            for _, x, d, q in sorted(cand):
                if x not in used and qs[d] is None:
                    qs[d] = q
                    used.add(x)
            return tuple(qs)

        u = [-1 + 2 * (i + 0.5) / n for i in range(n)]
        tried = {}
        for _ in range(TRIES if scatter else 1):
            rng.shuffle(u)
            qs = snap([(i + 0.5 + scatter * u[i] / 2) * gap for i in range(n)])
            if qs not in tried:
                tried[qs] = quick(qs)
        short = sorted(tried, key=lambda qs: tried[qs])[:SHORTLIST]
        scored = sorted((exact(qs), i, qs) for i, qs in enumerate(short))
        key, _, best = scored[0]
        return key, sorted(x for d, q in enumerate(best) for x in lights_of(d, q))

    cap, plain = attempt(0.0, 0.0)
    for share in EASE:
        key, lights = attempt(scatter * share, vary * share)
        if key[0] <= max(cap[0], side_swing):
            return P, lights, share
    return P, plain, 0.0


EXACT_MAX = 3            # the most chasers `count` holds to exactly that many in every frame (chasers_plan)


def _is_pattern(base):
    return bool(base) and isinstance(base[0], (list, tuple))


def chasers_plan(tree, base, head, seconds=20, every=2, tail=6, scatter=0, vary=0, side_swing=SIDE_SWING, count=None):
    """The plan of multi_chase() and chaser_over(): (path, pos_at, lead, P frames, [(launch frame, w, amp, k,
    th)], the share of scatter and vary used). A light launched at s0 is at bulb
    pos_at(_laps_at(t, w, amp, k, th) - lead) of the path t frames later. `base` None: over another look.

    `count` sets the number of lights instead of `every`. Up to EXACT_MAX, exactly that many are on the tree
    in every frame: a light's whole time on it, from its head coming in at the top to the last of its tail
    leaving the bottom, is the loop itself, so each comes in as the one before it goes. A light then turns
    some part of a lap over the whole ones each loop, which many lights cannot afford: they would all come
    round to one side. So past EXACT_MAX it is the even plan with `count` launches a trip, and one more light
    shows for the moment one is leaving as the next comes in. With scatter or vary it is the loose plan with
    `count` launches a trip."""
    path = top_down_path(tree)
    L = len(path)
    F = int(FPS * seconds)
    laps = _laps_down(tree, path)
    U = laps[-1]
    M = max(1, int(U))                              # whole laps per loop (see multi_chase)
    w = M / F
    top = next(i for i, x in enumerate(laps) if x >= min(1.0, U)) / min(1.0, U)       # bulbs per lap
    j1 = max(i for i, x in enumerate(laps) if x <= U - min(1.0, U))
    bottom = (L - 1 - j1) / (U - laps[j1])

    def pos_at(u):                                   # bulb position (float) on the path at u laps down
        if u <= 0:
            return u * top
        if u >= U:
            return L - 1 + (u - U) * bottom
        k = bisect.bisect_left(laps, u)
        a, b = laps[k - 1], laps[k]
        return k - 1 + (u - a) / (b - a) if b > a else float(k)

    lead = 1.0 / top                                 # start one bulb above the top
    n0 = count or max(1, round(F / int(FPS * every)))
    if (scatter or vary) and n0 <= LOOSE_LIGHTS_MAX:
        ang = _round_the_axis(tree, path)
        face = [[v for v in range(VIEWS) if math.cos(a - 2 * math.pi * v / VIEWS) > 0] for a, _ in ang]
        one = base is not None and not _is_pattern(base) and head != BRIGHTER
        lo, hi = (base[0], head[0]) if one else (0, 255)   # else a bulb's own color varies: count by share
        # a bulb shows lit once some channel's byte moves off base: at any share if a channel falls
        # (int() truncates), else from 1/rise of the way (clamp)
        amin = 1.0 / 255 if not one else 0.0 if any(h < b for b, h in zip(base, head)) else min(
            [1.0 / (h - b) for b, h in zip(base, head) if h > b] or [2.0])
        reach = tail * (1 - min(1.0, amin) ** (2.0 / 3))

        def pos_of(u):
            pos = pos_at(u - lead)
            return None if pos - tail >= L - 1 else pos

        def heads_of(ps):                            # each lit run's brightest bulb, first if tied
            out, run = [], None                      # run: [last bulb, best (-red, bulb)]
            for pos in ps:
                if amin:
                    first, end = int(math.ceil(pos - reach)), int(math.floor(pos + 1 - amin))
                else:
                    first, end = int(math.floor(pos - tail)) + 1, int(math.ceil(pos + 1)) - 1
                first, end = max(0, first), min(L - 1, end)
                if end < first:
                    continue
                best = None
                for j in {min(end, max(first, int(math.floor(pos)) + i)) for i in (0, 1)}:
                    d = pos - j
                    a = 1 + d if d < 0 else (1.0 if d <= 0.5 else (1 - d / tail) ** 1.5)
                    key = (-int(lo + (hi - lo) * a), j)
                    best = key if best is None or key < best else best
                if run is not None and first <= run[0] + 1:
                    run = [max(run[0], end), min(run[1], best)]
                else:
                    if run is not None:
                        out.append(run[1][1])
                    run = [end, best]
            if run is not None:
                out.append(run[1][1])
            return out

        P, lights, share = _loose_plan(F, w, M, n0, scatter, vary, side_swing, pos_of, heads_of, face,
                                       only=count is not None)
    elif count and count <= EXACT_MAX:
        w = (U + tail / bottom + lead) / F
        # launched between two frames, so a light is already showing in its first frame and in its last
        P, share = F, 0.0
        lights = [(math.floor(s0) + 0.5, w, 0, 0, 0) for s0 in _launches(w * F, F, count, only=True)]
    else:
        P, lights, share = F, [(s0, w, 0, 0, 0) for s0 in _launches(M, F, n0, count is not None)], 0.0
    return path, pos_at, lead, P, lights, share


BRIGHTER = "brighter"     # a head of each bulb's own color, brightened


def _head_on(c, head):
    """The head's color on a bulb showing `c`: `head`, or for BRIGHTER the bulb's own hue at full
    brightness, half way to warm white (a full red has no brighter red); a dark bulb gets warm white."""
    if head != BRIGHTER:
        return head
    top = max(c)
    return tuple((v * 255.0 / top + h) / 2 for v, h in zip(c, WHITE)) if top else WHITE


def _lit(path, pos_at, lead, P, lights, tail):
    """The chasers alone: for each of the P frames, [(bulb, share of the head's color)], unlit left out."""
    L = len(path)
    for f in range(P):
        amt = {}
        for s0, wj, amp, k, th in lights:
            t = (f - s0) % P
            while True:
                pos = pos_at(_laps_at(t, wj, amp, k, th) - lead)
                t += P
                if pos - tail >= L:
                    break
                for j in range(max(0, int(math.floor(pos - tail))), min(L, int(math.floor(pos)) + 2)):
                    d = pos - j
                    if -1 < d < 0:
                        a = 1 + d                    # the bulb the head is coming to
                    elif 0 <= d <= tail:
                        a = (1 - d / tail) ** 1.5 if d > 0.5 else 1.0
                    else:
                        continue
                    amt[j] = max(amt.get(j, 0.0), a)
        yield [(path[j], a) for j, a in amt.items() if a > 0]


def multi_chase(tree, base, head, seconds=20, every=2, tail=6, scatter=0, vary=0, side_swing=SIDE_SWING, count=None):
    """Lights running down the tree, a new one every `every` seconds, each taking about `seconds` from top to
    bottom, with `tail` bulbs fading behind it.

    `base`: one color, or a list of colors repeating along the string. `head`: a color, or BRIGHTER.
    `count`: how many lights are on the tree at once, in place of `every` (chasers_plan).
    `scatter` (0-1) makes the gaps between launches uneven, `vary` (0-0.5) lets pairs of lights speed up and
    ease off on their own, and `side_swing` caps what that may cost the sides' evenness (_loose_plan). With
    both at 0 the lights launch on an even beat at one pace.

    How it stays smooth and even:
    - Every light turns round the tree at the same rate in laps a second, so it drops at a steady pace and
      passes more bulbs where the laps are wide. The launches are nudged so that the lights sit evenly round
      the tree and stay that way, seen from any side.
    - A light comes in from just above the top, its head fading up over one bulb, and runs on past the bottom
      until its whole tail has left, so nothing pops in or out at either end.
    - A light outlives the loop: one still leaving the bottom is drawn along with the next, and the step from
      the last frame to the first is like any other."""
    path, pos_at, lead, P, lights, _ = chasers_plan(tree, base, head, seconds, every, tail, scatter, vary,
                                                    side_swing, count)
    under = [base[i % len(base)] for i in range(tree.leds)] if _is_pattern(base) else [base] * tree.leds
    frames = []
    for lit in _lit(path, pos_at, lead, P, lights, tail):
        cols = list(under)
        for i, a in lit:
            cols[i] = tuple(b + (h - b) * a for b, h in zip(under[i], _head_on(under[i], head)))
        frames.append(b"".join(clamp(c) for c in cols))
    return frames


def chaser_over(tree, over, head=WHITE, seconds=20, count=1, tail=6, scatter=0, vary=0, side_swing=SIDE_SWING):
    """`count` lights running down the tree over the Look `over`, which plays on underneath. Each frame is that
    look's own frame, byte for byte, but for the bulbs a chaser is on; its tail fades back to what the look
    shows at that moment. A stream, not a loop: the look's length and the chasers' need not match, and a
    streamed look goes underneath like any other. A stream that ends holds its last frame.
    The other settings are multi_chase()'s."""
    path, pos_at, lead, P, lights, _ = chasers_plan(tree, None, head, seconds, 2, tail, scatter, vary,
                                                    side_swing, count)
    lit = list(_lit(path, pos_at, lead, P, lights, tail))
    under = stream_build(over, tree)
    frame = None
    under = iter(under) if is_stream(under) else itertools.cycle(under)
    for f in itertools.count():
        frame = next(under, frame)
        if frame is None:
            return
        out = bytearray(frame)
        for i, a in lit[f % P]:
            c = tuple(frame[3 * i:3 * i + 3])
            out[3 * i:3 * i + 3] = clamp(b + (h - b) * a for b, h in zip(c, _head_on(c, head)))
        yield bytes(out)
