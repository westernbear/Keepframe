from copy import deepcopy

import cv2
import numpy as np
import pytest

from keepframe.launch.witness import direct_recorded_edit
from tests.test_launch_demo_evidence import demo  # noqa: F401 - shared fixture


def test_idle_lead_pruned_only_without_a_meaningful_earlier_state(demo, tmp_path):
    _, board, clip = demo
    im = np.full((180, 320, 3), (43, 63, 85), np.uint8)
    cv2.rectangle(im, (38, 28), (292, 144), (223, 235, 245), -1)
    path = tmp_path / 'extra'
    path.mkdir()
    times = [i / 4 for i in range(20)]
    frames=[]
    for i,t in enumerate(times):
        f = im.copy()
        if t >= 3.0:
            cv2.rectangle(f, (65, 109), (191, 134), (42, 136, 58), -1)
        dest=path/f'{i}.png'
        cv2.imwrite(str(dest),f)
        frames.append(dest.resolve().as_uri())
    clip['params']['clip'].update(duration=5,frame_times_s=times,frames=frames)
    clip['params']['demo'].update(out_s=5,action='Review the release',outcome='Approved',outcome_at_s=3.0,
          focus={'at_s':2.8,'rect':[.55,.43,.3,.22]},tighten_setup=True)
    no_trim=deepcopy(board)
    no_trim['shots'][1]['params']['demo']['tighten_setup']=False
    direct_recorded_edit(board)
    direct_recorded_edit(no_trim)
    d=clip['params']['direction']
    assert d['play_in_s'] >= 1.25 and d['cut_idle_setup_s'] >= 1.25
    assert clip['params']['demo']['in_s']==0
    assert no_trim['shots'][1]['params']['direction']['play_in_s']==0
    assert board['duration'] < no_trim['duration']

    mixed = deepcopy(no_trim)
    adjusted = mixed['shots'][1]
    different=im.copy()
    cv2.rectangle(different,(0,0),(151,174),(25,92,160),-1)
    active=path/'prior.png';cv2.imwrite(str(active),different)
    adjusted['params']['clip']['frames'][2]=active.resolve().as_uri()
    adjusted['params']['demo']['tighten_setup']=True
    direct_recorded_edit(mixed)
    assert adjusted['params']['direction']['play_in_s']==0
    assert adjusted['params']['direction']['cut_idle_setup_s']==0
