import random

from desktop_mcp.packets import control_signature, packet, scroll_step, visible_tree


def test_late_target_control_and_nearby_context_survive_compaction():
    tree = [{'id':f'0/{i}', 'role':'label', 'name':f'unrelated row {i}'} for i in range(300)]
    tree += [{'id':'0/301', 'role':'label', 'name':'Deployment date: November 12'},
             {'id':'0/302', 'role':'button', 'name':'Atlas', 'actions':['click']}]
    result = packet({'tree': tree})
    names = [n['name'] for n in result['observation']['tree']]
    assert 'Atlas' in names
    assert 'Deployment date: November 12' in names
    assert result['selection']['controls_complete']
    assert result['selection']['context_truncated']


def test_candidate_recall_is_measured_against_oracle_across_seeds():
    for seed in range(100):
        rng = random.Random(seed)
        tree = [{'id':str(i), 'role':'button', 'name':f'row {i}', 'actions':['click']} for i in range(40)]
        tree += [{'id':f'label{i}', 'role':'label', 'name':f'context {i}'} for i in range(100)]
        rng.shuffle(tree)
        result = packet({'tree':tree})
        retained = {n['id'] for n in result['observation']['tree']}
        assert all(str(i) in retained for i in range(40))
        assert result['selection']['retained_controls'] == 40


def test_over_budget_controls_are_explicitly_incomplete():
    tree = [{'id':str(i), 'role':'button', 'name':str(i)} for i in range(101)]
    result = packet({'tree':tree})
    assert not result['selection']['controls_complete']
    assert result['selection']['retained_controls'] == 100


def test_unrelated_counter_does_not_invalidate_controls_but_geometry_does():
    control = {'id':'0/1', 'role':'button', 'name':'Atlas', 'bounds':[0,0,20,20]}
    before = {'tree':[control, {'id':'0/2','role':'label','name':'Counter: 1'}]}
    after = {'tree':[control, {'id':'0/2','role':'label','name':'Counter: 2'}]}
    assert control_signature(before) == control_signature(after)
    moved = {'tree':[{**control,'bounds':[20,20,20,20]}]}
    assert control_signature(before) != control_signature(moved)


def test_password_fields_are_omitted_from_packet():
    result = packet({'tree':[{'id':'0','role':'password text','name':'private','text':'secret'}]})
    assert result['observation']['tree'] == []


def test_label_context_menu_actions_do_not_exhaust_control_budget():
    tree = [{'id':str(i),'role':'label','name':str(i),
             'actions':['clipboard.copy','link.open','menu.popup']} for i in range(200)]
    result = packet({'tree':tree})
    assert result['selection']['controls_complete']
    assert result['selection']['source_controls'] == 0


def test_scroll_policy_is_bounded_and_refines_on_reversal():
    assert scroll_step(0.1) == 6
    assert scroll_step(0.5) == 3
    assert scroll_step(0.9) == 1
    assert scroll_step(0.1, reversed_direction=True) == 1


def test_nested_viewport_clips_offscreen_rows_and_keeps_partial_targets():
    tree = [
        {'id':'0/0','role':'scroll pane','bounds':[20,100,500,300],'bounds_space':'window'},
        {'id':'0/0/0','role':'button','name':'outside pane','bounds':[20,50,100,20],'bounds_space':'window'},
        {'id':'0/0/1','role':'button','name':'partly visible','bounds':[20,390,100,30],'bounds_space':'window'},
        {'id':'0/0/2','role':'label','name':'outside window','bounds':[20,700,100,20],'bounds_space':'window'}]
    clipped = visible_tree(tree, {'size':[800,600],'at':[-1000,0]})
    assert [n.get('name') for n in clipped] == [None,'partly visible']


def test_screen_geometry_uses_window_origin():
    node = {'id':'0','role':'button','bounds':[-980,20,30,30],'bounds_space':'screen'}
    assert visible_tree([node], {'size':[800,600],'at':[-1000,0]}) == [node]
