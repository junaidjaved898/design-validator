from validator.checks import ds_compliance, prototype_graph, Issue
from validator.figma_client import Screen, find_figma_links
from validator.report import build_blocks, verdict
from validator.reviewer import _parse_json, load_rules


def test_links_from_slack_text():
    t = ("check this <https://www.figma.com/design/AbC123xyz/Checkout-v2?node-id=12-345&amp;t=abc|Checkout> "
         "and https://figma.com/file/ZZZ999/Old plus <https://www.figma.com/design/MAIN1/branch/BR22/Name?node-id=1-2>")
    links = find_figma_links(t)
    assert [(l.file_key, l.node_id) for l in links] == [
        ("AbC123xyz", "12:345"), ("ZZZ999", None), ("BR22", "1:2")]
    assert find_figma_links("no link here") == []


def _screen(sid, name, children):
    return Screen(id=sid, name=name, document={"id": sid, "name": name, "type": "FRAME", "children": children},
                  components={"c1": {"key": "LIBKEY", "name": "Button", "remote": True},
                              "c2": {"key": "LOCALKEY", "name": "My button", "remote": False}})


def test_ds_compliance():
    s = _screen("1:1", "Cart", [
        {"id": "1:2", "name": "Button", "type": "INSTANCE", "componentId": "c1",
         "fills": [{"type": "SOLID", "color": {"r": 1, "g": 0, "b": 0}}]},
        {"id": "1:3", "name": "My button", "type": "INSTANCE", "componentId": "c2"},
        {"id": "1:4", "name": "Card", "type": "FRAME", "children": []},
        {"id": "1:5", "name": "bg", "type": "RECTANGLE",
         "fills": [{"type": "SOLID", "color": {"r": 1, "g": 0, "b": 0}}]},
        {"id": "1:6", "name": "tokened", "type": "RECTANGLE",
         "fills": [{"type": "SOLID", "color": {"r": 0, "g": 0, "b": 0},
                    "boundVariables": {"color": {"id": "v"}}}]},
        {"id": "1:7", "name": "Title", "type": "TEXT", "characters": "Hi", "style": {"fontSize": 13}},
        {"id": "1:8", "name": "Styled", "type": "TEXT", "characters": "Hi", "styles": {"text": "s1", "fill": "s2"},
         "fills": [{"type": "SOLID", "color": {"r": 0, "g": 0, "b": 0}}]},
    ])
    issues = ds_compliance([s], {"LIBKEY"}, {"button", "card"})
    by_node = {i.node_id: i for i in issues}
    assert "1:2" not in by_node                      # library instance is fine
    assert by_node["1:3"].severity == "block"        # local component
    assert "detached" in by_node["1:4"].message      # frame named like a library component
    assert by_node["1:5"].evidence == "#FF0000"      # hardcoded colour
    assert "1:6" not in by_node and "1:8" not in by_node
    assert "text style" in by_node["1:7"].message


def test_prototype_graph():
    a = _screen("1:1", "Cart", [{"id": "1:2", "name": "Next", "type": "FRAME", "transitionNodeID": "2:1"}])
    b = _screen("2:1", "Pay", [{"id": "2:2", "name": "Pay now", "type": "FRAME",
                                "interactions": [{"actions": [{"destinationId": "9:9"}]}]}])
    c = _screen("3:1", "Orphan", [])
    g = prototype_graph([a, b, c])
    assert g["edges"] == ["Cart --[Next]--> Pay"]
    assert "Pay" in g["dead_ends"] and "Orphan" in g["unreachable"]
    assert len(g["broken_links"]) == 1


def test_report_and_parsing():
    issues = [Issue("block", "ds", "Cart", "1:3", "local component"),
              Issue("warn", "flow", "Pay", "", "no error state", "Flow spec: Checkout")]
    assert verdict(issues) == "block" and verdict([]) == "pass"
    title, blocks = build_blocks("KEY", "https://figma.com/design/KEY/x", 2, "Summary.", issues, ["x"])
    assert "1 blocker(s), 1 warning(s)" in title
    assert any("node-id=1-3" in str(b) for b in blocks)
    assert _parse_json('```json\n{"summary": "ok", "issues": []}\n```')["summary"] == "ok"
    assert "UX memory" in load_rules()
