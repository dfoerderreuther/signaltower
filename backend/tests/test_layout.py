import unittest

from app.layout import AGENT, layout, nearest_free


def node(i, **kw):
    return {"id": i, "kind": "agent", "group_id": None, "source_id": None, "target_ids": [], **kw}


class CloseByTest(unittest.TestCase):
    def test_new_box_sits_next_to_the_board(self):
        rects = [(0, 0, 2000, 500)]
        x, y = nearest_free(*AGENT, rects)
        self.assertLess(x, 2000)  # below, not right of a wide board
        self.assertLessEqual(y, 600)

    def test_loose_nodes_stay_near_groups_in_scattered_places(self):
        groups = [{"id": f"g{k}", "x": (k % 2) * 620, "y": (k // 2) * 420, "width": 560, "height": 360} for k in range(8)]
        nodes = [node(f"m{k}", group_id=f"g{k}") for k in range(8)] + [node("a"), node("b")]
        right, bottom = 620 + 560, 3 * 420 + 360  # the groups' outer edges
        for x, y in layout(nodes, groups).values():
            aside = max(-(x + AGENT[0]), x - right, -(y + AGENT[1]), y - bottom, 0)
            self.assertLess(aside, 400, (x, y))


if __name__ == "__main__":
    unittest.main()
