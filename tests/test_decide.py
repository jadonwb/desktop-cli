from desktop_mcp import decide as d
from desktop_mcp.decide import Option


SEMANTIC = Option("click|0", "Activate “Save” (button)", {"action": "click"}, {"id": "0"})
VISUAL = Option("visual_click", "Click the control", {"action": "click"})
DRAG = Option("visual_drag", "Drag", {"action": "drag"})
BOX = {"box": {"left": .1, "top": .1, "right": .2, "bottom": .2}}


def choose(option, offered, p=.9, **extra):
    """Answers where `option` scores p and every other option scores 0.1."""
    return {"done": {"noul": .1}, **{k: {"noul": p if o is option else .1}
                                     for k, o in d.option_ids(offered).items()}, **extra}


def test_done_wins():
    assert d.decide({"done": {"noul": .9}}, [SEMANTIC]).kind == "done"


def test_confident_choice_acts():
    decision = d.decide(choose(SEMANTIC, [SEMANTIC]), [SEMANTIC])
    assert decision.kind == "act" and decision.option is SEMANTIC


def test_unsettled_options_pause():
    # Between the thresholds nothing clearly carries out the milestone.
    assert d.decide(choose(SEMANTIC, [SEMANTIC], p=.6), [SEMANTIC]).reason == "uncertain"
    assert d.decide(choose(SEMANTIC, [SEMANTIC], p=.2), [SEMANTIC]).kind == "pause"


def test_malformed_answers_pause():
    assert d.decide({}, [SEMANTIC]).kind == "pause"
    assert d.decide({"done": {"noul": "yes"}, "option_0": {"noul": 7}}, [SEMANTIC]).kind == "pause"


def test_accessible_control_beats_a_higher_visual_option():
    offered = [VISUAL, SEMANTIC]
    answers = {"done": {"noul": .1}, "option_0": {"noul": .95}, "option_1": {"noul": .8},
               "target_visible": {"noul": .9}, "target_box": BOX}
    assert d.decide(answers, offered).option is SEMANTIC


def test_best_option_wins_and_order_does_not_matter():
    other = Option("click|1", "Activate “Cancel” (button)", {"action": "click"}, {"id": "1"})
    for offered in ([SEMANTIC, other], [other, SEMANTIC]):
        answers = {"done": {"noul": .1}, **{k: {"noul": .9 if o is SEMANTIC else .75}
                                            for k, o in d.option_ids(offered).items()}}
        assert d.decide(answers, offered).option is SEMANTIC


def test_visual_action_needs_a_visible_target_box():
    offered = [VISUAL]
    assert d.decide(choose(VISUAL, offered, target_visible={"noul": .2}, target_box=BOX), offered).reason == "target_not_found"
    assert d.decide(choose(VISUAL, offered, target_visible={"noul": .9}), offered).reason == "target_not_found"
    decision = d.decide(choose(VISUAL, offered, target_visible={"noul": .9}, target_box=BOX), offered)
    assert decision.kind == "act" and decision.target["left"] == .1


def test_visual_scroll_uses_the_scroll_area_box():
    scroll = Option("visual_scroll_down", "Scroll down", {"action": "scroll", "direction": "down"})
    area = {"box": {"left": .3, "top": .3, "right": .7, "bottom": .7}}
    answers = choose(scroll, [scroll], target_visible={"noul": .9}, target_box=BOX)
    assert d.decide(answers, [scroll]).reason == "target_not_found"
    answers.update(scroll_visible={"noul": .9}, scroll_box=area)
    assert d.decide(answers, [scroll]).target == area["box"]
    _, questions, _ = d.request("Scroll.", None, {}, [scroll], [], {}, "/x.png")
    assert {"scroll_visible", "scroll_box"} <= set(questions)


def test_drag_needs_a_destination():
    offered = [DRAG]
    answers = choose(DRAG, offered, target_visible={"noul": .9}, target_box=BOX)
    assert d.decide(answers, offered).reason == "target_not_found"
    answers.update(destination_visible={"noul": .9}, destination_box=BOX)
    assert d.decide(answers, offered).reason == "uncertain"  # no anchor yet
    answers["destination_anchor"] = {"choice": "right", "probabilities": {"right": .9}}
    decision = d.decide(answers, offered)
    assert decision.destination == BOX["box"] and decision.anchor == "right"


def test_done_is_judged_against_the_expected_result():
    state, questions, _ = d.request("Open it.", None, {}, [SEMANTIC], [], {}, None, ["The dialog is open."])
    assert state["expected_result"] == "The dialog is open."
    assert "`expected_result`" in questions["done"]["instructions"]["question"]
    state, _, _ = d.request("Open it.", None, {}, [SEMANTIC], [], {}, None)
    assert state["expected_result"] == "Open it."


def test_start_frame_is_added_once_the_view_has_changed():
    state, questions, images = d.request("Scroll.", None, {}, [VISUAL], [], {}, "/b.png", None, "/a.png")
    assert images[state["start_frame"]] == "/a.png" and images[state["current_frame"]] == "/b.png"
    assert "`start_frame`" in questions["done"]["instructions"]["question"]
    state, _, images = d.request("Scroll.", None, {}, [VISUAL], [], {}, "/a.png", None, "/a.png")
    assert "start_frame" not in state and len(images) == 1


def test_request_asks_visual_questions_only_with_an_image():
    _, questions, images = d.request("Save.", None, {}, [SEMANTIC, VISUAL], [], {}, None)
    assert set(questions) == {"done", "option_0", "option_1"} and images == {}
    assert questions["option_0"]["instructions"]["action"] == SEMANTIC.label
    state, questions, images = d.request("Save.", "the disk icon", {}, [SEMANTIC, VISUAL], [], {}, "/x.png")
    assert {"target_visible", "target_box"} <= set(questions)
    assert "destination_box" not in questions
    assert state["current_frame"] in images


def test_screen_lists_controls_without_ids_or_geometry():
    observation = {"tree": [{"id": "0/1", "role": "check box", "name": "Smooth scrolling", "checked": False,
                             "context": "Preferences / Scrolling", "bounds": [1, 2, 3, 4]}]}
    assert d.screen(observation) == ["check box “Smooth scrolling” in Preferences / Scrolling (off)"]
    assert d.screen({"tree_error": "no frame"}).startswith("Accessibility unavailable")


def test_detail_crop_is_offered_after_an_image_grounded_action():
    _, questions, images = d.request("Select Light.", None, {}, [VISUAL], [], {}, "/b.png", None, None, "/crop.png")
    ref = next(r for r, path in images.items() if path == "/crop.png")
    assert ref in questions["done"]["instructions"]["question"]
    assert all(ref not in str(q) for k, q in questions.items() if k != "done")
    _, _, images = d.request("Select Light.", None, {}, [VISUAL], [], {}, None, None, None, "/crop.png")
    assert "/crop.png" not in images.values()


def test_a_drag_that_fell_short_continues_at_a_lower_bar():
    drag = Option("visual_drag", "Drag the Vibrance slider to its destination", {"action": "drag"})
    answers = {"done": {"noul": .1}, "option_0": {"noul": .55},
               "target_visible": {"noul": .95}, "target_box": BOX,
               "destination_visible": {"noul": .9}, "destination_box": BOX,
               "destination_anchor": {"choice": "center", "probabilities": {"center": .9}}}
    assert d.decide(answers, [drag]).reason == "uncertain"      # normally below ACT_AT
    follow = d.decide(answers, [drag], again="visual_drag")
    assert follow.kind == "act" and follow.reason == "continue"
    assert follow.target == BOX["box"] and follow.destination == BOX["box"] and follow.anchor == "center"
    assert d.decide(answers, [drag], again="some_other_option").kind == "pause"
    answers["option_0"]["noul"] = .3                             # too weak even to continue
    assert d.decide(answers, [drag], again="visual_drag").kind == "pause"
