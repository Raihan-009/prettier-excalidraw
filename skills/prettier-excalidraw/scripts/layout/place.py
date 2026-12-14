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

The nodes within a rank are laid out in the order stage 2 gave, not in spec
order: stage 2 has already removed the crossings, and laying the nodes out in
spec order would put them straight back.

A **free region** child is not laid out here. A region is only placed once it
has a size, and the size is what #51 computes, so stage 3 leaves those
regions alone and records a warning for each. A region with explicit
coordinates is a fixed child and is placed like any other fixed child. See
the "What #51 has to change in stage 3" section of the README.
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
        c = graph.containers.get(node_id)
        if c is None:
            return 0.0, 0.0
        return c.w or 0.0, c.h or 0.0
    return n.w or 0.0, n.h or 0.0


def _is_fixed(graph, element_id):
    """True when the element keeps the coordinates the spec gave it.

    A node is fixed when it has explicit `x` / `y`. A region is fixed the same
    way: a region with explicit `x` / `y` keeps them, because its size comes
    with them. A region without coordinates is not fixed, and not free
    either: #51 sizes the containers, so this stage leaves it alone.
    """
    n = graph.nodes.get(element_id)
    if n is not None:
        return n.fixed is not None
    c = graph.containers.get(element_id)
    return c is not None and c.fixed is not None


def _is_free(graph, element_id):
    """True when the element is laid out here rather than kept where it is.

    A free region is not: its size is only known once #51 has sized the
    containers, and a region of unknown size cannot be placed without
    guessing. #51 lays those out, so they are left out here.
    """
    if element_id in graph.containers:
        return False
    n = graph.nodes.get(element_id)
    return n is not None and n.fixed is None


def _set_position(graph, element_id, x, y):
    """Write the coordinates onto a node or a region."""
    n = graph.nodes.get(element_id)
    if n is not None:
        n.x, n.y = x, y
        return
    c = graph.containers.get(element_id)
    if c is not None:
        c.x, c.y = x, y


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
    # and where they start across, so the row sits beside them. The lowest
    # fixed child is the one that reaches furthest down; a child above the
    # origin counts too, so the row follows it rather than the origin.
    lowest = None
    leading = None
    for nid in fixed:
        pos = graph.nodes[nid].fixed if nid in graph.nodes else graph.containers[nid].fixed
        w, h = _extent(graph, nid)
        bottom = pos[1] + h
        if lowest is None or bottom > lowest:
            lowest = bottom
        if leading is None or pos[0] < leading:
            leading = pos[0]
    if lowest is None:
        lowest = 0.0
    if leading is None:
        leading = 0.0
    row_y = _snap_up(lowest + MIXED_ROW_GAP)
    cross = _snap(leading)
    for nid in free:
        w, h = _extent(graph, nid)
        _set_position(graph, nid, cross, row_y)
        cross = _next_on_grid(cross + w, SIBLING_GAP)
    # The root has no container id, but it is still a level that mixes fixed
    # and free children, so it warns too: the caller needs to be able to tell
    # a normal layout from one that fell back to the mixed rule. The warning
    # is per container, so laying the same container out twice does not
    # repeat it.
    name = container_id if container_id is not None else "root"
    warning = f"layout: mixed container {name}"
    if warning not in graph.warnings:
        graph.warnings.append(warning)


def place(graph: Graph, container_id, orders):
    """Assign `node.x` / `node.y` to the children of `container_id`.

    `orders` is stage 2's `{rank: [node_ids]}`. The rank axis follows
    `graph.direction`; each rank is centred on the cross-axis, its nodes about
    20 px apart edge to edge, and every coordinate lands on the 20 px grid.
    The nodes within a rank are placed in the order `orders` gives them, so
    the crossings stage 2 removed stay removed.

    Nodes with explicit coordinates keep them (rule 1). A container that mixes
    fixed and free children places its free children in a row 60 px below the
    lowest fixed child and records a warning. A free region child is left to
    #51, which is the stage that sizes the containers; it is reported in
    `graph.warnings` rather than dropped silently.

    Every placed node ends up with an `x` and a `y`, the fixed ones included,
    so `node.fixed is not None` is what tells a later stage which coordinates
    were computed here and which were copied from the spec.
    """
    kids = list(graph.children(container_id))
    ranked = {}
    for r, ids in orders.items():
        for nid in ids:
            ranked[nid] = r

    # A region is a child like any other, but only once it has a size: #51
    # sizes the containers, and until then a free region's size is unknown, so
    # it is left out of the layout here and placed by that stage. A region
    # with explicit coordinates keeps them and is treated as fixed, because
    # its size comes with them.
    free = [nid for nid in kids if _is_free(graph, nid)]
    fixed = [nid for nid in kids if _is_fixed(graph, nid)]

    # A free region is left to #51, so say so rather than dropping it
    # silently: whoever reads the warnings knows the region was not placed
    # here and why.
    for nid in kids:
        if nid in graph.containers and nid not in fixed:
            warning = f"layout: region {nid} not placed by stage 3; #51 lays it out"
            if warning not in graph.warnings:
                graph.warnings.append(warning)

    # A fixed node keeps its coordinates (rule 1). They are written back so the
    # model carries a complete set of positions, exactly as the free nodes get.
    for nid in fixed:
        pos = graph.nodes[nid].fixed if nid in graph.nodes else graph.containers[nid].fixed
        _set_position(graph, nid, pos[0], pos[1])

    if fixed and free:
        _place_mixed(graph, container_id, free, fixed)
        return

    # The nodes in a rank are laid out in the order stage 2 gave, not in spec
    # order: stage 2 has already removed the crossings, and putting the nodes
    # back in spec order would put the crossings straight back into the
    # coordinates (rule 4 is what stage 2 applied, not what stage 3 repeats).
    by_rank = {}
    for r, ids in orders.items():
        placed = [nid for nid in ids if nid in free]
        if placed:
            by_rank.setdefault(r, []).extend(placed)
    # A node stage 2 did not order still has to be placed. It has no rank of its
    # own, so it joins rank 0, after the nodes stage 2 did order.
    for nid in free:
        if nid not in ranked:
            by_rank.setdefault(0, []).append(nid)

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
        # leaves the centre closest to the axis. When the two candidate
        # shifts are exactly equally close the tie goes to the even step
        # number, which is what `round()` does: an exact half rounds to the
        # even neighbour. The earlier code said the smaller shift won, which
        # was never true: the test after the `round()` could not fire.
        if positions:
            first, last = positions[0], positions[-1] + extents[-1]
            mid = (first + last) / 2.0
            shift = -GRID * int(round(mid / GRID))
        else:
            shift = 0
        for nid, pos in zip(ids, positions):
            x = _snap_up(rank_pos) if horizontal else int(pos + shift)
            y = int(pos + shift) if horizontal else _snap_up(rank_pos)
            _set_position(graph, nid, x, y)

        # the next rank starts after this one, plus the gap between them
        gap = 0
        if i + 1 < len(ranks_sorted):
            gap = _gap_between(graph, container_id, r, ranks_sorted[i + 1], ranked)
        # The next rank's origin is the first grid position at least the gap
        # beyond where this rank actually ends, so the realised gap is never
        # below the one `_gap_between` computed.
        rank_pos = _next_on_grid(_snap_up(rank_pos) + along, gap)
