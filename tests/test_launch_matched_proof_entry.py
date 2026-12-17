"""A product view may separate into two apertures only when it is still the same native source."""
import numpy as np

from keepframe.launch.witness import link_stable_split_entries


def scenario(monkeypatch):
    frame=np.full((120,160,3),32,dtype=np.uint8)
    images=[frame.copy() for _ in range(20)]
    monkeypatch.setattr('keepframe.launch.witness._read_frame',lambda path: images[int(path)])
    clip={'frames':[str(n) for n in range(20)],'frame_times_s':[n*.25 for n in range(20)],'w':160,'h':120}
    outgoing={'id':'a','template':'ui_clip','sequence':{'group':'a','index':1,'count':2},'dur':2.,
          'params':{'clip':clip,'direction':{'source':'editor_annotation','play_in_s':0.,'play_out_s':1.70}}}
    incoming={'id':'b','template':'ui_clip','in':'cut','sequence':{'group':'a','index':2,'count':2},'dur':2.,
          'params':{'clip':clip,'direction':{'source':'editor_annotation','play_in_s':2.,'play_out_s':4.,
         'action_s':3.44,'paired_panels':[{'role':'control','protected_rect':[.59,.1,.3,.2]},
                                        {'role':'result','protected_rect':[.08,.48,.56,.34]}]}}}
    return [outgoing,incoming], images


def test_original_full_frame_can_separate_once_without_adding_playtime(monkeypatch):
    shots,_=scenario(monkeypatch)
    link_stable_split_entries(shots,24)
    match=shots[1]['params']['direction']['split_entry']
    assert match['from_shot']=='a'
    assert 0<match['fade_s']<match['settled_s']<=.55
    assert match['settled_s'] < shots[1]['params']['direction']['action_s']-2.-.55
    assert shots[1]['dur']==2.


def test_source_replacement_and_immediate_click_prevent_a_fake_match(monkeypatch):
    shots,frames=scenario(monkeypatch)
    frames[7][10:66,10:90]=244
    link_stable_split_entries(shots,24)
    assert 'split_entry' not in shots[1]['params']['direction']
    frames[7][:]=32
    shots[1]['params']['direction']['action_s']=2.25
    link_stable_split_entries(shots,24)
    assert 'split_entry' not in shots[1]['params']['direction']
