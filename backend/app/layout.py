"""Auto layout for a project's board.

Layered layout (left to right along the trigger flow): longest-path layers with cycles broken,
barycenter ordering to reduce crossings, rows aligned with their predecessors so chains read
as straight lines. Groups are fixed (position, size, members): only nodes outside groups move,
and none is placed on a group. Unconnected nodes go in a grid below.
"""

from collections import defaultdict

AGENT = (236, 118)  # default sizes when the board hasn't measured a node
TRIGGER = (190, 78)
COL_GAP = 80
ROW_GAP = 36
COMPONENT_GAP = 90
ORIGIN = (60, 60)
GRID_COLS = 4
COLLAPSED = (240, 76)  # a collapsed group on the board (matches the web board)
COLLAPSED_DESC = (240, 112)  # ... with a description
CLEAR = 24  # free space kept around groups and between nodes


def _layers(ids: list[str], edges: list[tuple[str, str]]) -> dict[str, int]:
    """Longest-path layer per node; back edges (cycles) are ignored."""
    out = defaultdict(list)
    for a, b in edges:
        out[a].append(b)
    state: dict[str, int] = {}  # 1 = on stack, 2 = done
    forward: list[tuple[str, str]] = []

    def dfs(start: str) -> None:
        stack = [(start, iter(out[start]))]
        state[start] = 1
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[node] = 2
                stack.pop()
            elif state.get(nxt) == 1:
                continue  # back edge: cycle
            else:
                forward.append((node, nxt))
                if nxt not in state:
                    state[nxt] = 1
                    stack.append((nxt, iter(out[nxt])))

    indeg = defaultdict(int)
    for _, b in edges:
        indeg[b] += 1
    for i in sorted(ids, key=lambda i: indeg[i]):  # sources first, so cycles break at sensible places
        if i not in state:
            dfs(i)
    layer = {i: 0 for i in ids}
    for _ in range(len(ids)):
        changed = False
        for a, b in forward:
            if layer[a] + 1 > layer[b]:
                layer[b] = layer[a] + 1
                changed = True
        if not changed:
            break
    return layer


def _components(ids: list[str], edges: list[tuple[str, str]]) -> list[list[str]]:
    parent = {i: i for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in edges:
        parent[find(a)] = find(b)
    groups: dict[str, list[str]] = defaultdict(list)
    for i in ids:  # keeps the input order inside each component
        groups[find(i)].append(i)
    return list(groups.values())


def _layered(ids: list[str], edges: list[tuple[str, str]], size: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]:
    """Positions (top-left, relative to 0,0) for one connected component."""
    layer = _layers(ids, edges)
    n_layers = max(layer.values()) + 1
    cols: list[list[str]] = [[] for _ in range(n_layers)]
    for i in ids:
        cols[layer[i]].append(i)
    preds, succs = defaultdict(list), defaultdict(list)
    for a, b in edges:
        if layer[a] < layer[b]:
            preds[b].append(a)
            succs[a].append(b)

    # order within columns: barycenter sweeps, down and up
    def sweep(cols_order, neighbours):
        for c in cols_order:
            pos = {}
            for k, col in enumerate(cols):
                for r, i in enumerate(col):
                    pos[i] = r
            def key(i):
                ns = [pos[n] for n in neighbours[i]]
                return sum(ns) / len(ns) if ns else pos[i]
            cols[c].sort(key=key)

    for _ in range(4):
        sweep(range(1, n_layers), preds)
        sweep(range(n_layers - 2, -1, -1), succs)

    # x: column by column, widest node sets the column width
    xs, x = [], 0.0
    for col in cols:
        xs.append(x)
        x += max(size[i][0] for i in col) + COL_GAP

    # y: align with predecessors' centres, then push apart to remove overlaps
    y: dict[str, float] = {}
    for c, col in enumerate(cols):
        want = {}
        for i in col:
            ps = [y[p] + size[p][1] / 2 for p in preds[i] if p in y]
            want[i] = (sum(ps) / len(ps) - size[i][1] / 2) if ps else None
        cursor = 0.0
        for i in col:
            top = want[i] if want[i] is not None else cursor
            top = max(top, cursor)
            y[i] = top
            cursor = top + size[i][1] + ROW_GAP
    # a node without predecessors (e.g. the first agent) sits level with its successors' centre
    for c in range(n_layers - 2, -1, -1):
        cursor = 0.0
        for i in cols[c]:
            ss = [y[s] + size[s][1] / 2 for s in succs[i]]
            if not preds[i] and ss:
                y[i] = max(cursor, sum(ss) / len(ss) - size[i][1] / 2)
            y[i] = max(y[i], cursor)
            cursor = y[i] + size[i][1] + ROW_GAP
    top = min(y.values())
    return {i: (xs[layer[i]], y[i] - top) for i in ids}


def _bbox(pos: dict[str, tuple[float, float]], size: dict[str, tuple[float, float]]) -> tuple[float, float]:
    if not pos:
        return 0.0, 0.0
    return (max(pos[i][0] + size[i][0] for i in pos), max(pos[i][1] + size[i][1] for i in pos))


def arrange(ids: list[str], edges: list[tuple[str, str]], size: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]:
    """Connected components stacked top to bottom (largest first), loose nodes in a grid below."""
    edges = [(a, b) for a, b in edges if a in size and b in size and a != b]
    comps = _components(ids, edges)
    linked = sorted([c for c in comps if len(c) > 1], key=len, reverse=True)
    loose = [c[0] for c in comps if len(c) == 1]
    pos: dict[str, tuple[float, float]] = {}
    y = 0.0
    for comp in linked:
        cset = set(comp)
        local = _layered(comp, [(a, b) for a, b in edges if a in cset], size)
        for i, (px, py) in local.items():
            pos[i] = (px, py + y)
        y += _bbox(local, size)[1] + COMPONENT_GAP
    if loose:
        cw = max(size[i][0] for i in loose) + COL_GAP
        row_y, row_h = y, 0.0
        for k, i in enumerate(loose):
            if k and k % GRID_COLS == 0:
                row_y += row_h + ROW_GAP
                row_h = 0.0
            pos[i] = ((k % GRID_COLS) * cw, row_y)
            row_h = max(row_h, size[i][1])
    return pos


def nearest_free(w: float, h: float, rects: list[tuple[float, float, float, float]],
                 anchor: tuple[float, float] | None = None, gap: float = COL_GAP / 2) -> tuple[float, float]:
    """A free place for a w x h box right next to what is on the board (rects: x, y, w, h). With an
    anchor, the place closest to it; else the one that makes the board grow the least."""
    if not rects:
        return anchor or ORIGIN
    left, top = min(r[0] for r in rects), min(r[1] for r in rects)
    right, bottom = max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects)
    spots = [anchor] if anchor else []
    for x, y, rw, rh in rects:
        for sx in (x, x + rw - w):
            spots += [(sx, y + rh + gap), (sx, y - gap - h)]
        for sy in (y, y + rh - h):
            spots += [(x + rw + gap, sy), (x - gap - w, sy)]
    free = [(x, y) for x, y in spots
            if not any(x < ox + ow + CLEAR and ox < x + w + CLEAR and y < oy + oh + CLEAR and oy < y + h + CLEAR
                       for ox, oy, ow, oh in rects)]

    def cost(p: tuple[float, float]) -> tuple[float, float]:
        x, y = p
        if anchor:
            return (abs(x - anchor[0]) + abs(y - anchor[1]), 0)
        # the longer side decides, so the board stays roughly landscape and "Fit All" stays readable
        width = max(right, x + w) - min(left, x)
        height = max(bottom, y + h) - min(top, y)
        cx, cy = (left + right) / 2, (top + bottom) / 2
        return (max(width, height * 1.6), abs(x + w / 2 - cx) + abs(y + h / 2 - cy))

    x, y = min(free, key=cost)  # beside the outermost box is always free
    return round(x), round(y)


def group_rect(g: dict) -> tuple[float, float, float, float]:
    """The space a group takes on the board."""
    if g.get("collapsed"):
        w, h = COLLAPSED_DESC if g.get("description") else COLLAPSED
    else:
        w, h = g.get("width") or 0, g.get("height") or 0
    return g.get("x") or 0, g.get("y") or 0, w, h


def _edges(nodes: list[dict], size: dict) -> list[tuple[str, str]]:
    edges: list[tuple[str, str]] = []
    for n in nodes:
        if n["kind"] == "trigger":
            if n.get("source_id") in size:
                edges.append((n["source_id"], n["id"]))
            edges += [(n["id"], t) for t in n.get("target_ids") or [] if t in size]
    return edges


def flow_layout(nodes: list[dict], groups: list[dict], sizes: dict[str, tuple[float, float]] | None = None) -> dict:
    """Everything left to right along the triggers, each group as one box (its members move with it).
    Returns {group id or loose node id: (x, y)}."""
    sizes = sizes or {}
    size = {n["id"]: tuple(sizes.get(n["id"]) or (TRIGGER if n["kind"] == "trigger" else AGENT)) for n in nodes}
    box = {g["id"]: group_rect(g)[2:] for g in groups}
    member = {n["id"]: n["group_id"] for n in nodes if n.get("group_id") in box}
    box |= {i: s for i, s in size.items() if i not in member}
    links = [(member.get(a, a), member.get(b, b)) for a, b in _edges(nodes, size)]
    pos = arrange(list(box), list(dict.fromkeys(links)), box)
    return {i: (round(x + ORIGIN[0]), round(y + ORIGIN[1])) for i, (x, y) in pos.items()}


def layout(nodes: list[dict], groups: list[dict], sizes: dict[str, tuple[float, float]] | None = None) -> dict:
    """nodes: {id, kind, group_id, source_id, target_ids}; groups: {id, x, y, width, height, collapsed}.
    Groups are left as they are (position, size and their members): only nodes outside groups are
    arranged, along the triggers, and placed close to the groups they connect to.
    Returns {node id: (x, y)}."""
    sizes = sizes or {}
    gids = {g["id"] for g in groups}
    size = {n["id"]: tuple(sizes.get(n["id"]) or (TRIGGER if n["kind"] == "trigger" else AGENT)) for n in nodes}
    edges = _edges(nodes, size)
    member = {n["id"]: n["group_id"] for n in nodes if n.get("group_id") in gids}
    loose = [n["id"] for n in nodes if n["id"] not in member]
    loose_edges = [(a, b) for a, b in edges if a not in member and b not in member]

    def shifted(pos: dict, x: float, y: float) -> dict:
        return {i: (round(px + x), round(py + y)) for i, (px, py) in pos.items()}

    if not groups:
        return shifted(arrange(loose, loose_edges, size), *ORIGIN)

    rect = {g["id"]: group_rect(g) for g in groups}
    taken = list(rect.values())
    out: dict[str, tuple[float, float]] = {}
    unlinked: list[str] = []

    def place(ids: list[str], anchor: tuple[float, float] | None, local: dict) -> None:
        w, h = _bbox(local, size)
        x, y = nearest_free(w, h, taken, anchor(w) if anchor else None)
        out.update(shifted(local, x, y))
        taken.append((x, y, w, h))

    for comp in _components(loose, loose_edges):
        cset = set(comp)
        sources = [rect[member[a]] for a, b in edges if b in cset and a in member]
        targets = [rect[member[b]] for a, b in edges if a in cset and b in member]
        if not sources and not targets:
            unlinked += comp
            continue
        # right of the groups that lead here, else left of the groups it leads to
        if sources:
            anchor = lambda w: (max(r[0] + r[2] for r in sources) + COL_GAP, min(r[1] for r in sources))
        else:
            anchor = lambda w: (min(r[0] for r in targets) - COL_GAP - w, min(r[1] for r in targets))
        place(comp, anchor, arrange(comp, [(a, b) for a, b in loose_edges if a in cset], size))
    if unlinked:
        uset = set(unlinked)
        place(unlinked, None, arrange(unlinked, [(a, b) for a, b in loose_edges if a in uset], size))
    return out
