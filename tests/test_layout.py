"""Tests for the auto-layout package (scripts/layout). One class per stage; stages
not yet implemented are skipped so contributors can add their class as they land."""
import os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "prettier-excalidraw", "scripts")
sys.path.insert(0, SCRIPTS)

from layout import (  # noqa: E402
    from_spec,
    direction,
    layout,
    Graph,
    Node,
    Edge,
    rank,
    order,
    crossings,
    place,
)


def measure(it):
    """Stand-in for build.py's measurement: fixed sizes so tests are easy to reason about."""
    return it.get("w", 240), it.get("h", 70)


SPEC = {
    "layout": "lr",
    "elements": [
        {"id": "r", "type": "region", "title": "[ cluster ]", "x": 0, "y": 0, "w": 800, "h": 400},
        {"id": "inner", "type": "region", "title": "[ inner ]", "x": 40, "y": 200, "w": 400, "h": 160},
        {"id": "a", "type": "box", "label": "a", "x": 40, "y": 60},            # inside r by bounds
        {"id": "b", "type": "box", "label": "b", "x": 60, "y": 240},           # inside inner by bounds
        {"id": "c", "type": "box", "label": "c", "in": "r"},                   # explicit membership, no coords
        {"id": "d", "type": "box", "label": "d"},                              # top level, no coords
        {"id": "e", "type": "box", "label": "e", "x": 1000, "y": 0},           # top level, fixed
        {"type": "arrow", "from": "a", "to": "b", "label": "writes orders"},
        {"type": "arrow", "from": "b", "to": "d"},
        {"type": "arrow", "from": "e", "to": "r", "label": "in"},
    ],
}


class TestGraphModel(unittest.TestCase):
    def setUp(self):
        self.g = from_spec(SPEC, measure)

    def test_parents_by_bounds_membership_and_top_level(self):
        n = self.g.nodes
        self.assertEqual(n["a"].parent, "r")
        self.assertEqual(n["b"].parent, "inner", "innermost region wins")
        self.assertEqual(n["c"].parent, "r", "explicit 'in' key")
        self.assertIsNone(n["d"].parent)
        self.assertEqual(self.g.containers["inner"].parent, "r")
        self.assertEqual(set(self.g.root), {"r", "d", "e"})
        self.assertEqual(set(self.g.containers["r"].children), {"inner", "a", "c"})

    def test_fixed_and_sizes(self):
        self.assertEqual(self.g.nodes["a"].fixed, (40, 60))
        self.assertIsNone(self.g.nodes["c"].fixed)
        self.assertEqual((self.g.nodes["a"].w, self.g.nodes["a"].h), (240, 70))
        self.assertEqual(self.g.containers["r"].w, 800)

    def test_edges_and_label_widths(self):
        e = next(x for x in self.g.edges if x.src == "a" and x.dst == "b")
        self.assertAlmostEqual(e.label_w, len("writes orders") * 11 + 40)
        self.assertEqual(next(x for x in self.g.edges if x.src == "b").label_w, 0)

    def test_edges_within_lift_to_container_level(self):
        # inside r: a -> b becomes a -> inner (b is lifted to its container)
        within_r = {(e.src, e.dst) for e in self.g.edges_within("r")}
        self.assertIn(("a", "inner"), within_r)
        # at root: e -> r stays, b -> d becomes r -> d
        at_root = {(e.src, e.dst) for e in self.g.edges_within(None)}
        self.assertEqual(at_root, {("e", "r"), ("r", "d")})

    def test_direction_and_errors(self):
        self.assertEqual(direction({"elements": []}), "lr")
        with self.assertRaises(ValueError):
            direction({"layout": "diagonal", "elements": []})
        bad = {"elements": [{"id": "x", "type": "box", "label": "x", "in": "nope"}]}
        with self.assertRaises(ValueError):
            from_spec(bad, measure)
        with self.assertRaises(NotImplementedError):
            layout(SPEC, measure)


def _graph(direction="lr"):
    """An empty Graph for tests that build the model by hand."""
    return Graph(direction=direction)


def _box(g, id_):
    g.nodes[id_] = Node(id=id_, kind="box", w=240, h=70)
    g.root.append(id_)


class TestRank(unittest.TestCase):
    """Stage 1 (#48): longest-path ranks with deterministic cycle breaking."""

    def _rank(self, edges, nodes=()):
        """Rank a top-level graph with the given edges and isolated nodes."""
        g = _graph()
        for e in nodes:
            _box(g, e)
        seen = []
        for src, dst in edges:
            for e in (src, dst):
                if e not in seen:
                    seen.append(e)
                    _box(g, e)
            g.edges.append(Edge(src=src, dst=dst))
        return rank(g, None)

    def test_chain(self):
        r = self._rank((("a", "b"), ("b", "c")))
        self.assertEqual(r, {"a": 0, "b": 1, "c": 2})

    def test_diamond_dag_takes_the_longest_path(self):
        r = self._rank((("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")))
        self.assertEqual(r, {"a": 0, "b": 1, "c": 1, "d": 2})

    def test_longest_path_not_shortcut(self):
        # a -> b -> d and the shortcut a -> d: d ranks 2, not 1
        r = self._rank((("a", "b"), ("b", "d"), ("a", "d")))
        self.assertEqual(r["d"], 2)

    def test_cycle_drops_the_back_edge_found_last(self):
        # a -> b -> c -> a: the DFS finds c -> a as the back edge and drops it
        r = self._rank((("a", "b"), ("b", "c"), ("c", "a")))
        self.assertEqual(r, {"a": 0, "b": 1, "c": 2})

    def test_two_cycles_are_both_broken(self):
        # a -> b -> a and b -> c -> b: the last-seen back edges (c -> b, then
        # b -> a) are dropped, leaving the chain a -> b -> c
        r = self._rank((("a", "b"), ("b", "a"), ("b", "c"), ("c", "b")))
        self.assertEqual(r, {"a": 0, "b": 1, "c": 2})

    def test_disconnected_graph(self):
        # a -> b, then isolated c, then d -> e
        r = self._rank((("a", "b"), ("d", "e")), nodes=("c",))
        self.assertEqual(r, {"a": 0, "b": 1, "c": 0, "d": 0, "e": 1})

    def test_isolated_nodes_rank_zero(self):
        g = _graph()
        _box(g, "lonely")
        self.assertEqual(rank(g, None), {"lonely": 0})

    def test_regions_are_ignored_their_children_ranked(self):
        g = from_spec(SPEC, measure)
        # at the root, b -> d lifts to r -> d and e -> r stays: e, r, d
        self.assertEqual(rank(g, None), {"e": 0, "r": 1, "d": 2})
        # inside r, a -> b lifts to a -> inner; c is isolated
        self.assertEqual(rank(g, "r"), {"inner": 1, "a": 0, "c": 0})
        self.assertEqual(set(g.containers["r"].children), set(rank(g, "r")))

    def test_rank_is_a_function_of_the_spec_alone(self):
        # same graph twice: identical output (determinism, README rule 4)
        self.assertEqual(self._rank((("a", "b"), ("b", "c"), ("c", "a"))),
                         self._rank((("a", "b"), ("b", "c"), ("c", "a"))))


class TestOrder(unittest.TestCase):
    """Stage 2 (#49): barycentre ordering within each rank."""

    def _make(self, nodes, edges, ranks):
        """A top-level graph: nodes in spec order, then edges."""
        g = _graph()
        for n in nodes:
            _box(g, n)
        for src, dst in edges:
            g.edges.append(Edge(src=src, dst=dst))
        return g, {n: ranks[n] for n in nodes}

    def test_bipartite_naive_crosses_barycentre_does_not(self):
        # spec order puts x before y, but a feeds y and b feeds x
        g, ranks = self._make(
            ["a", "b", "x", "y"], [("a", "y"), ("b", "x")],
            {"a": 0, "b": 0, "x": 1, "y": 1},
        )
        initial = {0: ["a", "b"], 1: ["x", "y"]}
        self.assertEqual(crossings(initial, g.edges), 1)
        result = order(g, None, ranks)
        self.assertEqual(result, {0: ["a", "b"], 1: ["y", "x"]})
        self.assertEqual(crossings(result, g.edges), 0)

    def test_a_bad_initial_order_is_repaired(self):
        # rank 0 spec order is b, a while rank 1 is x, y: a feeds x and
        # b feeds y, so the initial orders cross and a sweep must repair
        # one of the two ranks (here: the sweeps align them with 0 crossings)
        g, ranks = self._make(
            ["b", "a", "x", "y"], [("a", "x"), ("b", "y")],
            {"b": 0, "a": 0, "x": 1, "y": 1},
        )
        initial = {0: ["b", "a"], 1: ["x", "y"]}
        self.assertEqual(crossings(initial, g.edges), 1)
        result = order(g, None, ranks)
        self.assertEqual(crossings(result, g.edges), 0)

    def test_spec_order_is_stable_when_no_edges(self):
        g, ranks = self._make(["n1", "n2", "n3"], [],
                                {"n1": 0, "n2": 0, "n3": 0})
        self.assertEqual(order(g, None, ranks), {0: ["n1", "n2", "n3"]})

    def test_sweeps_that_do_not_help_change_nothing(self):
        # already crossing-free: the initial order wins the tie
        g, ranks = self._make(
            ["a", "b", "x", "y"], [("a", "x"), ("b", "y")],
            {"a": 0, "b": 0, "x": 1, "y": 1},
        )
        self.assertEqual(
            order(g, None, ranks), {0: ["a", "b"], 1: ["x", "y"]}
        )

    def test_ties_break_on_spec_order(self):
        # two rank-1 nodes with the same barycentre keep their spec order
        g, ranks = self._make(
            ["a", "x", "y"], [("a", "x"), ("a", "y")],
            {"a": 0, "x": 1, "y": 1},
        )
        self.assertEqual(
            order(g, None, ranks), {0: ["a"], 1: ["x", "y"]}
        )

    def test_three_ranks_stay_consistent(self):
        # a chain a -> m -> z with a second path b -> m: no crossings, and
        # every rank keeps exactly its own nodes
        g, ranks = self._make(
            ["a", "b", "m", "z"],
            [("a", "m"), ("b", "m"), ("m", "z")],
            {"a": 0, "b": 0, "m": 1, "z": 2},
        )
        result = order(g, None, ranks)
        self.assertEqual(sorted(result), [0, 1, 2])
        self.assertEqual(crossings(result, g.edges), 0)

    def test_crossings_counts_inverted_pairs(self):
        g, _ = self._make(
            ["a", "b", "x", "y"], [("a", "y"), ("b", "x")],
            {"a": 0, "b": 0, "x": 1, "y": 1},
        )
        self.assertEqual(crossings({0: ["a", "b"], 1: ["x", "y"]}, g.edges), 1)
        self.assertEqual(crossings({0: ["a", "b"], 1: ["y", "x"]}, g.edges), 0)
        # edges spanning ranks are not crossing partners until bent (#52)
        g2, _ = self._make(
            ["a", "b", "x", "y", "z"],
            [("a", "z"), ("b", "x"), ("x", "z")],
            {"a": 0, "b": 0, "x": 1, "y": 1, "z": 2},
        )
        self.assertEqual(
            crossings({0: ["a", "b"], 1: ["x", "y"], 2: ["z"]}, g2.edges), 0
        )


class TestPlace(unittest.TestCase):
    """Stage 3 (#50): ranks and orders become coordinates on the 20 px grid."""

    # A spec with no fixed elements and several ranks, so the ranked path runs
    # and the grid, overlap and determinism checks cover real placements.
    # rank 0: a, b, c (three siblings)   rank 1: d   rank 2: e
    RANKED = {
        "layout": "lr",
        "elements": [
            {"id": "a", "type": "box", "label": "a"},
            {"id": "b", "type": "box", "label": "b"},
            {"id": "c", "type": "box", "label": "c"},
            {"id": "d", "type": "box", "label": "d"},
            {"id": "e", "type": "box", "label": "e"},
            {"type": "arrow", "from": "a", "to": "d"},
            {"type": "arrow", "from": "b", "to": "d"},
            {"type": "arrow", "from": "c", "to": "d"},
            {"type": "arrow", "from": "d", "to": "e"},
        ],
    }

    def _placed(self, spec=None, container_id=None):
        """Build the model, rank and order it, then place it."""
        g = from_spec(spec if spec is not None else SPEC, measure)
        orders = order(g, container_id, rank(g, container_id))
        place(g, container_id, orders)
        return g, orders

    def _placed_ranked(self, spec=None):
        """Place a spec whose root has no fixed elements, so the ranked path runs."""
        g = from_spec(spec if spec is not None else self.RANKED, measure)
        place(g, None, order(g, None, rank(g, None)))
        return g

    def test_positions_land_on_the_20px_grid(self):
        """Every computed coordinate is a multiple of 20 (rule 3)."""
        g = self._placed_ranked()
        for nid, n in g.nodes.items():
            if n.x is None or n.y is None:
                continue
            for axis, v in (("x", n.x), ("y", n.y)):
                self.assertEqual(v % 20, 0, f"{nid}.{axis} = {v} is off the 20 px grid")

    def test_explicit_coordinates_win(self):
        """A fixed node keeps its coordinates, even off the grid (rule 1)."""
        g = from_spec(SPEC, measure)
        orders = order(g, None, rank(g, None))
        place(g, None, orders)
        self.assertEqual((g.nodes["e"].x, g.nodes["e"].y), (1000, 0),
                         "the fixed node must not be moved")

    def test_no_two_boxes_overlap(self):
        """Nothing placed in a rank or across ranks may overlap."""
        g = self._placed_ranked()
        placed = [(nid, n) for nid, n in g.nodes.items()
                  if n.fixed is None and n.x is not None and n.y is not None]
        self.assertGreater(len(placed), 1, "the spec must place more than one box")
        for i, (aid, a) in enumerate(placed):
            for bid, b in placed[i + 1:]:
                overlap = (a.x < b.x + b.w and b.x < a.x + a.w
                           and a.y < b.y + b.h and b.y < a.y + a.h)
                self.assertFalse(overlap, f"{aid} overlaps {bid}")

    def test_siblings_in_a_rank_keep_the_gap(self):
        """The nodes in a rank keep at least the 20 px gap (rule 3).

        The style guide asks for "~20 px between siblings" and "snap to a 20 px
        grid". A box whose height is not a multiple of 20 can only honour both
        by rounding up, so the gap is at least 20 px.
        """
        g = self._placed_ranked()
        siblings = ["a", "b", "c"]
        for first, second in zip(siblings, siblings[1:]):
            p, q = g.nodes[first], g.nodes[second]
            gap = q.y - (p.y + p.h)
            self.assertGreaterEqual(gap, 20,
                                    f"{first} and {second} keep the 20 px gap, got {gap}")

    def test_three_siblings_keep_the_gap(self):
        """Three siblings in a rank keep the gap between every pair (rule 3).

        Two siblings can be placed exactly 20 px apart even when the box
        height is not a multiple of the grid, because the first one sits on
        the grid line and the second one is snapped up from it. Three
        siblings are where a wrongly-snapped accumulated offset shows up: the
        third lands closer than the gap the guide asks for.
        """
        spec = {
            "layout": "lr",
            "elements": [
                {"id": "a", "type": "box", "label": "a"},
                {"id": "b", "type": "box", "label": "b"},
                {"id": "c", "type": "box", "label": "c"},
                {"id": "d", "type": "box", "label": "d"},
            ],
        }
        g = from_spec(spec, measure)
        place(g, None, order(g, None, rank(g, None)))
        for first, second in (("a", "b"), ("b", "c"), ("c", "d")):
            p, q = g.nodes[first], g.nodes[second]
            gap = q.y - (p.y + p.h)
            self.assertGreaterEqual(gap, 20,
                                    f"{first} and {second} keep the 20 px gap, got {gap}")

    def test_siblings_of_different_sizes_keep_the_gap(self):
        """Siblings of different heights keep the gap between every pair.

        The sizes in a rank are usually all the same, so a layout that reads
        the wrong sibling's size goes unnoticed. Here the first box is 90 px
        tall and the second 40 px, so the gap has to be measured from where
        the first one actually ends.
        """
        spec = {
            "layout": "lr",
            "elements": [
                {"id": "a", "type": "box", "label": "a", "h": 90},
                {"id": "b", "type": "box", "label": "b", "h": 40},
                {"id": "c", "type": "box", "label": "c", "h": 60},
            ],
        }
        g = from_spec(spec, measure)
        place(g, None, order(g, None, rank(g, None)))
        for first, second in (("a", "b"), ("b", "c")):
            p, q = g.nodes[first], g.nodes[second]
            gap = q.y - (p.y + p.h)
            self.assertGreaterEqual(gap, 20,
                                    f"{first} and {second} keep the 20 px gap, got {gap}")

    def test_gap_between_ranks_fits_the_widest_label(self):
        """The gap between two ranks fits the widest label on the edge (rule 3).

        "writes orders" is 13 characters, so the label is 11 * 13 + 40 = 183 px
        wide. The gap is at least that, rounded up onto the grid.
        """
        spec = {
            "layout": "lr",
            "elements": [
                {"id": "a", "type": "box", "label": "a"},
                {"id": "b", "type": "box", "label": "b"},
                {"type": "arrow", "from": "a", "to": "b", "label": "writes orders"},
            ],
        }
        g = from_spec(spec, measure)
        orders = order(g, None, rank(g, None))
        place(g, None, orders)
        a, b = g.nodes["a"], g.nodes["b"]
        gap = b.x - (a.x + a.w)
        self.assertGreaterEqual(gap, 183, "the gap fits the label width")
        self.assertLessEqual(gap, 183 + 20, "the gap is the label width, rounded up to the grid")

    def test_gap_between_ranks_is_at_least_120px(self):
        """An unlabelled edge still gets the 120 px floor (rule 3)."""
        spec = {
            "layout": "lr",
            "elements": [
                {"id": "a", "type": "box", "label": "a"},
                {"id": "b", "type": "box", "label": "b"},
                {"type": "arrow", "from": "a", "to": "b"},
            ],
        }
        g = from_spec(spec, measure)
        orders = order(g, None, rank(g, None))
        place(g, None, orders)
        a, b = g.nodes["a"], g.nodes["b"]
        self.assertGreaterEqual(b.x - (a.x + a.w), 120, "the floor is 120 px")

    def test_gap_between_ranks_holds_for_a_box_width_off_the_grid(self):
        """The 120 px floor holds for a box whose width is not a multiple of 20.

        A width of 250 is legal and build.py preserves it, so the gap has to
        be measured from where the box actually ends rather than from an
        accumulated position. Otherwise the realised gap drifts below the
        floor on every second rank.
        """
        spec = {
            "layout": "lr",
            "elements": [
                {"id": "a", "type": "box", "label": "a", "w": 250},
                {"id": "b", "type": "box", "label": "b", "w": 250},
                {"id": "c", "type": "box", "label": "c", "w": 250},
                {"type": "arrow", "from": "a", "to": "b"},
                {"type": "arrow", "from": "b", "to": "c"},
            ],
        }
        g = from_spec(spec, measure)
        place(g, None, order(g, None, rank(g, None)))
        for first, second in (("a", "b"), ("b", "c")):
            p, q = g.nodes[first], g.nodes[second]
            gap = q.x - (p.x + p.w)
            self.assertGreaterEqual(gap, 120,
                                    f"{first} and {second} keep the 120 px floor, got {gap}")

    def test_rank_is_centred_on_the_cross_axis(self):
        """The run of a rank is centred on the cross-axis.

        The run is the span from the first node's leading edge to the last
        node's trailing edge. A run whose extent is not a multiple of two grid
        steps cannot sit exactly on the axis, so the centre is within half a
        grid step of it.
        """
        spec = {
            "layout": "lr",
            "elements": [
                {"id": "a", "type": "box", "label": "a"},
                {"id": "b", "type": "box", "label": "b"},
            ],
        }
        g = from_spec(spec, measure)
        orders = order(g, None, rank(g, None))
        place(g, None, orders)
        a, b = g.nodes["a"], g.nodes["b"]
        run_mid = (a.y + (b.y + b.h)) / 2
        self.assertLessEqual(abs(run_mid), 10, "the rank run is centred on the cross-axis")

    def test_rank_is_centred_with_different_sized_siblings(self):
        """The run is centred even when the siblings are not the same size.

        The centre of the run and the mean of the box centres are different
        numbers once the boxes have different heights, so this pins the
        metric that "centred" actually means.
        """
        spec = {
            "layout": "lr",
            "elements": [
                {"id": "a", "type": "box", "label": "a", "h": 40},
                {"id": "b", "type": "box", "label": "b", "h": 100},
            ],
        }
        g = from_spec(spec, measure)
        place(g, None, order(g, None, rank(g, None)))
        a, b = g.nodes["a"], g.nodes["b"]
        run_mid = (a.y + (b.y + b.h)) / 2
        self.assertLessEqual(abs(run_mid), 10,
                             f"the rank run is centred on the cross-axis, got {run_mid}")

    def test_tb_direction_puts_the_ranks_on_y(self):
        """In "tb" the rank axis runs down y instead of across x."""
        spec = {
            "layout": "tb",
            "elements": [
                {"id": "a", "type": "box", "label": "a"},
                {"id": "b", "type": "box", "label": "b"},
                {"type": "arrow", "from": "a", "to": "b"},
            ],
        }
        g = from_spec(spec, measure)
        orders = order(g, None, rank(g, None))
        place(g, None, orders)
        a, b = g.nodes["a"], g.nodes["b"]
        self.assertGreater(b.y, a.y, "in tb the second rank is lower down")
        self.assertEqual(a.x, b.x, "in tb the ranks share a column")

    def test_placement_is_deterministic(self):
        """The same spec gives the same coordinates every time (rule 4)."""
        first = self._placed_ranked()
        second = self._placed_ranked()
        for nid, n in first.nodes.items():
            other = second.nodes[nid]
            self.assertEqual((n.x, n.y), (other.x, other.y),
                             f"{nid} must land in the same place every time")

    def test_mixed_container_places_free_children_below_the_fixed_one(self):
        """A container mixing fixed and free children warns and rows them (rule 1)."""
        spec = {
            "layout": "lr",
            "elements": [
                {"id": "r", "type": "region", "title": "[ cluster ]", "x": 0, "y": 0, "w": 800, "h": 400},
                {"id": "fixed", "type": "box", "label": "fixed", "x": 40, "y": 60},
                {"id": "free", "type": "box", "label": "free", "in": "r"},
            ],
        }
        g = from_spec(spec, measure)
        place(g, "r", order(g, "r", rank(g, "r")))
        free, fixed = g.nodes["free"], g.nodes["fixed"]
        self.assertGreaterEqual(free.y, fixed.y + fixed.h + 60,
                                "the free child goes 60 px below the lowest fixed child")
        self.assertLessEqual(free.y, fixed.y + fixed.h + 60 + 20,
                              "the offset is 60 px, rounded up to the grid")
        self.assertIn("layout: mixed container r", g.warnings,
                      "a mixed container warns")

    def test_mixed_container_in_tb_does_not_overlap_the_fixed_child(self):
        """In "tb" the free child still sits below the fixed one, not on it.

        "Below" is a vertical notion whichever way the ranks run, so in "tb"
        the row of free children moves down in y and spreads out in x. A
        version that applied the offset along the cross axis would drop the
        free child straight onto the fixed one.
        """
        spec = {
            "layout": "tb",
            "elements": [
                {"id": "r", "type": "region", "title": "[ cluster ]", "x": 0, "y": 0, "w": 800, "h": 400},
                {"id": "fixed", "type": "box", "label": "fixed", "x": 0, "y": 0},
                {"id": "free", "type": "box", "label": "free", "in": "r"},
            ],
        }
        g = from_spec(spec, measure)
        place(g, "r", order(g, "r", rank(g, "r")))
        free, fixed = g.nodes["free"], g.nodes["fixed"]
        self.assertGreaterEqual(free.y, fixed.y + fixed.h + 60,
                                "the free child goes 60 px below the lowest fixed child")
        overlap = (fixed.x < free.x + free.w and free.x < fixed.x + fixed.w
                   and fixed.y < free.y + free.h and free.y < fixed.y + fixed.h)
        self.assertFalse(overlap, "the free child must not land on the fixed one")

    def test_a_mixed_root_level_warns(self):
        """The root level warns too when it mixes fixed and free children.

        The root has no container id, but it is still a level that fell back
        to the mixed rule, so the caller needs to hear about it.
        """
        spec = {
            "layout": "lr",
            "elements": [
                {"id": "fixed", "type": "box", "label": "fixed", "x": 40, "y": 60},
                {"id": "free", "type": "box", "label": "free"},
            ],
        }
        g = from_spec(spec, measure)
        place(g, None, order(g, None, rank(g, None)))
        self.assertIn("layout: mixed container root", g.warnings,
                      "a mixed root level warns")

    def test_builds_and_lints_clean(self):
        """A laid-out spec builds, and the result has no overlap findings."""
        import build, lint

        spec = {
            "layout": "lr",
            "elements": [
                {"id": "a", "type": "box", "label": "a"},
                {"id": "b", "type": "box", "label": "b"},
                {"id": "c", "type": "box", "label": "c"},
                {"type": "arrow", "from": "a", "to": "b", "label": "writes orders"},
                {"type": "arrow", "from": "b", "to": "c"},
            ],
        }
        g = from_spec(spec, measure)
        place(g, None, order(g, None, rank(g, None)))
        for it in spec["elements"]:
            n = g.nodes.get(it.get("id"))
            if n is not None and n.x is not None:
                it["x"], it["y"] = n.x, n.y

        import tempfile, json
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out.excalidraw")
            with open(out, "w", encoding="utf-8") as f:
                json.dump(build.Builder(spec).build(), f)
            findings = lint.lint(out)
            rules = {f["rule"] for f in findings}
            self.assertNotIn("box-overlap", rules, "the layout must not overlap boxes")
            self.assertNotIn("arrow-through-box", rules,
                             "the layout must not run an arrow through a box")

    def test_a_mixed_container_in_tb_builds_and_lints_clean(self):
        """A mixed container in "tb" builds without an overlap finding."""
        import build, lint

        spec = {
            "layout": "tb",
            "elements": [
                {"id": "r", "type": "region", "title": "[ cluster ]", "x": 0, "y": 0, "w": 800, "h": 400},
                {"id": "fixed", "type": "box", "label": "fixed", "x": 0, "y": 0},
                {"id": "free", "type": "box", "label": "free", "in": "r"},
            ],
        }
        g = from_spec(spec, measure)
        place(g, "r", order(g, "r", rank(g, "r")))
        for it in spec["elements"]:
            n = g.nodes.get(it.get("id"))
            if n is not None and n.x is not None:
                it["x"], it["y"] = n.x, n.y

        import tempfile, json
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out.excalidraw")
            with open(out, "w", encoding="utf-8") as f:
                json.dump(build.Builder(spec).build(), f)
            findings = lint.lint(out)
            rules = {f["rule"] for f in findings}
            self.assertNotIn("box-overlap", rules, "the layout must not overlap boxes")


@unittest.skip("stage 4 (#51) not implemented")
class TestRegions(unittest.TestCase):
    pass


@unittest.skip("stage 5 (#52) not implemented")
class TestNudgeAndIntegration(unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()
