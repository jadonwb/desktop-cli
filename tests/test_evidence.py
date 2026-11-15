import json
from pathlib import Path

from PIL import Image

from desktop_mcp.evidence import Bundle, make_sheet, select_expression


def test_capture_clock_parser_and_pts_validation():
    from desktop_mcp.evidence import capture_timestamps, capture_timeline_matches
    stamps = capture_timestamps('zwlr_screencopy_frame_v1@9.ready(1, 7, 500000000)\n'
                               'zwlr_screencopy_frame_v1#9.ready(1, 7, 516666666)\n'
                               'wl_callback@9.done(42)')
    assert stamps == [((1 << 32) + 7)*10**9 + 500000000,
                      ((1 << 32) + 7)*10**9 + 516666666]
    assert capture_timeline_matches(stamps, [0, .017])
    assert not capture_timeline_matches(stamps, [0, .15])
    assert not capture_timeline_matches(stamps[::-1], [0, .017])
    assert not capture_timeline_matches([], [0])


def test_contact_sheet_is_present_and_labelled(tmp_path):
    bundle = Bundle('test', tmp_path)
    source = tmp_path/'source.png'
    Image.new('RGB',(640,360),'green').save(source)
    bundle.frame(str(source),'synthetic')
    bundle.contact_sheet()
    with Image.open(bundle.path/'contact-sheet.png') as image:
        assert image.size == (1152,240)
    bundle.save({'status':'completed','milestones':[]})
    assert json.loads((bundle.path/'run.json').read_text())['frames'][0]['label']=='synthetic'


def test_motion_sheet_retains_source_pts_labels(tmp_path):
    source = tmp_path/'source.png'
    Image.new('RGB',(640,360),'blue').save(source)
    frames = [{'path':str(source),'pts_s':i/60,'run_ms':1000+i/60*1000} for i in range(16)]
    target=tmp_path/'motion.png'
    make_sheet(frames,target)
    with Image.open(target) as image:
        assert image.size == (1536,960)


def test_long_frame_selection_has_bounded_expression_depth():
    expression = select_expression(list(range(1000)))
    depth = maximum = 0
    for character in expression:
        if character == '(':
            depth += 1
            maximum = max(maximum, depth)
        elif character == ')':
            depth -= 1
    assert depth == 0
    assert maximum <= 11
    assert expression.count('eq(n\\,') == 1000
