"""Stage 3 of the auto-layout series (#50): turn ranks and orders into coordinates.

`place(graph, container_id, orders)` writes `node.x` / `node.y` for the
children of a container, so a spec can leave the coordinates out and let the
builder work out where everything goes. The rank axis follows the graph's
direction ("lr" puts the ranks left to right, "tb" puts them top to bottom)
and each rank is centred on the cross-axis.

The gaps come from rule 3 of the README: the nodes in a rank sit about 20 px
apart edge to edge, and the gap between two ranks fits the widest label on any
edge between them, clamped to 120-400 px. Every coordinate lands on the 20 px
grid. A node with explicit coordinates is never moved (rule 1), and a
container that mixes fixed and free children puts its free children in a row
60 px below the lowest fixed one. Standard library only.
"""
from .graph import Graph

GRID = 20            # every coordinate is a multiple of this
SIBLING_GAP = 20     # about this much edge to edge between the nodes in a rank
RANK_GAP_MIN = 120   # narrowest gap between two ranks
RANK_GAP_MAX = 400   # widest gap between two ranks
MIXED_ROW_GAP = 60   # below the lowest fixed child in a mixed container


def _snap(v):
    """Round down to the 20 px grid."""
    return int(v // GRID) * GRID


def _snap_up(v):
    """Round up to the 20 px grid.

    Positions are snapped up so a node never lands closer to its neighbour
    than the gap the style guide asks for: the guide says "~20 px between
    siblings" and "snap to a 20 px grid", and a box whose height is not a
    multiple of 20 can only honour both by rounding up.
    """
    return int(-(-v // GRID)) * GRID


def _next_on_grid(end, gap):
    """The first grid position at least `gap` beyond `end`.

    `end` is where the previous element stops. The result is a multiple of
    the grid, so an element placed there is on the grid, and the distance
    from `end` is never smaller than `gap`.

    Placing the element at this position rather than snapping an accumulated
    offset matters: a box that is 70 px tall leaves only 10 px to the next
    grid line, so snapping the offset would put the next element 10 px away
    instead of the 20 px the guide asks for.
    """
    return _snap_up(end + gap)


def _extent(graph, node_id):
    """The node's (width, height), tolerating a node that has neither."""
    n = graph.nodes.get(node_id)
    if n is None:
        return 0.0, 0.0
    return n.w or 0.0, n.h or 0.0


def _horizontal(graph):
    """True when the ranks run left to right."""
    return graph.direction == "lr"


def _gap_between(graph, container_id, rank, next_rank, ranks):
    """The gap between two ranks: the widest label on any edge between them.

    The edge's `label_w` is the width the rule in the layout README gives a
    label: `11 px * label length + 40`. The rule clamps that to 120-400 px.
    The rendered label the builder draws is narrower than that, so the gap
    this produces is comfortably wider than the text it holds.
    """
    widest = 0.0
    for e in graph.edges_within(container_id):
        a, b = ranks.get(e.src), ranks.get(e.dst)
        if a is None or b is None:
            continue
        if (a, b) == (rank, next_rank) or (a, b) == (next_rank, rank):
            widest = max(widest, e.label_w)
    return int(min(RANK_GAP_MAX, max(RANK_GAP_MIN, widest)))


def _place_mixed(graph, container_id, free, fixed):
    """A container with fixed and free children: put the free ones in a row.

    Rule 1 of the README: the unfixed children go in a row 60 px below the
    lowest fixed child, with a warning, so a hand-placed element keeps its
    place and the rest of the container stays tidy around it.

    "Below" is a vertical notion, so the row always sits lower in y than the
    fixed children, whichever way the ranks run. The row of free children
    spreads along x, starting beside the fixed children rather than at the
    origin of the drawing.
    """
    # How far the fixed children reach down, so the row starts clear of them,
    # and where they start across, so the row sits beside them.
    lowest = 0.0
    leading = None
    for nid in fixed:
        n = graph.nodes[nid]
        w, h = _extent(graph, nid)
        lowest = max(lowest, n.fixed[1] + h)
        if leading is None or n.fixed[0] < leading:
            leading = n.fixed[0]
    if leading is None:
        leading = 0.0
    row_y = _snap_up(lowest + MIXED_ROW_GAP)
    cross = _snap(leading)
    for nid in free:
        n = graph.nodes[nid]
        w, h = _extent(graph, nid)
        n.x = cross
        n.y = row_y
        cross = _next_on_grid(cross + w, SIBLING_GAP)
    # The root has no container id, but it is still a level that mixes fixed
    # and free children, so it warns too: the caller needs to be able to tell
    # a normal layout from one that fell back to the mixed rule.
    name = container_id if container_id is not None else "root"
    graph.warnings.append(f"layout: mixed container {name}")


def place(graph: Graph, container_id, orders):
    """Assign `node.x` / `node.y` to the children of `container_id`.

    `orders` is stage 2's `{rank: [node_ids]}`. The rank axis follows
    `graph.direction`; each rank is centred on the cross-axis, its nodes about
    20 px apart edge to edge, and every coordinate lands on the 20 px grid.

    Nodes with explicit coordinates keep them (rule 1). A container that mixes
    fixed and free children places its free children in a row 60 px below the
    lowest fixed child and records a warning.

    Every placed node ends up with an `x` and a `y`, the fixed ones included,
    so `node.fixed is not None` is what tells a later stage which coordinates
    were computed here and which were copied from the spec.
    """
    kids = list(graph.children(container_id))
    ranked = {}
    for r, ids in orders.items():
        for nid in ids:
            ranked[nid] = r

    free = [nid for nid in kids if nid in graph.nodes and graph.nodes[nid].fixed is None]
    fixed = [nid for nid in kids if nid in graph.nodes and graph.nodes[nid].fixed is not None]

    # A fixed node keeps its coordinates (rule 1). They are written back so the
    # model carries a complete set of positions, exactly as the free nodes get.
    for nid in fixed:
        n = graph.nodes[nid]
        n.x, n.y = n.fixed

    if fixed and free:
        _place_mixed(graph, container_id, free, fixed)
        return

    by_rank = {}
    for nid in free:
        by_rank.setdefault(ranked.get(nid, 0), []).append(nid)
    # ties break on element order in the spec (rule 4)
    order_of = {nid: i for i, nid in enumerate(kids)}
    for r in by_rank:
        by_rank[r].sort(key=lambda nid: order_of[nid])

    horizontal = _horizontal(graph)
    rank_pos = 0.0
    ranks_sorted = sorted(by_rank)
    for i, r in enumerate(ranks_sorted):
        ids = by_rank[r]
        # how far the rank reaches along the rank axis
        along = 0.0
        for nid in ids:
            w, h = _extent(graph, nid)
            along = max(along, w if horizontal else h)
        # The run along the cross-axis, centred on the axis. The nodes are laid
        # out first, each one placed so the gap to its predecessor is at least
        # the gap the style guide asks for, and the whole run is then shifted by
        # a single grid step so it sits centred on the axis. Shifting the run
        # as one keeps every gap inside it intact.
        positions = []
        extents = []
        cross = 0.0
        for k, nid in enumerate(ids):
            w, h = _extent(graph, nid)
            extent = h if horizontal else w
            if k:
                # The next node starts at the first grid position at least the
                # gap beyond where the previous one stops. Placing it there
                # keeps it on the grid and keeps the gap at least the size
                # the style guide asks for. Snapping the accumulated offset
                # instead would let a node land closer to its predecessor than
                # the gap asks for, because the snap rounds the total down
                # relative to where the previous node actually sits.
                cross = _next_on_grid(positions[-1] + extents[-1], SIBLING_GAP)
            positions.append(cross)
            extents.append(extent)
        # Centre the run on the axis. The run's extent is not always a
        # multiple of two grid steps, so the shift is the grid step that
        # leaves the centre closest to the axis. Two shifts can tie; the
        # smaller one wins, so the run leans towards the origin.
        if positions:
            first, last = positions[0], positions[-1] + extents[-1]
            mid = (first + last) / 2.0
            shift = -GRID * int(round(mid / GRID))
            if abs(mid + shift) > abs(mid + shift - GRID):
                shift -= GRID
        else:
            shift = 0
        for nid, pos in zip(ids, positions):
            n = graph.nodes[nid]
            if horizontal:
                n.x = _snap_up(rank_pos)
                n.y = pos + shift
            else:
                n.y = _snap_up(rank_pos)
                n.x = pos + shift

        # the next rank starts after this one, plus the gap between them
        gap = 0
        if i + 1 < len(ranks_sorted):
            gap = _gap_between(graph, container_id, r, ranks_sorted[i + 1], ranked)
        # The next rank's origin is the first grid position at least the gap
        # beyond where this rank actually ends, so the realised gap is never
        # below the one `_gap_between` computed.
        rank_pos = _next_on_grid(_snap_up(rank_pos) + along, gap)
