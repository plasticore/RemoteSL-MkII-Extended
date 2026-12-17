# Run from RemoteSL_MkII_Extended with python3 ../test_offline.py
from types import SimpleNamespace as N
import ast,sys,pathlib
valid=lambda o:o is not None
sys.modules.update({'Live':N(Clip=N(MidiClipType=N(step_sequencer=1))),'ableton.v2.base':N(liveobj_valid=valid)})
for f in pathlib.Path('.').glob('*.py'):compile(f.read_text(),str(f),'exec')
exec(open("session.py").read())
exec(open("device_mapping.py").read().replace('from .session import WIDTH',''))
track=N(has_midi_input=True,is_frozen=False)
log=[]
clip=N(is_midi_clip=True,midi_clip_type=1,name='Bass')
slot=N(clip=clip,has_clip=True,canonical_parent=track,fire=lambda:log.append('fire'),stop=lambda:log.append('stop'))
song=N(view=N(selected_track=track,highlighted_clip_slot=slot,detail_clip=clip))
seq=StepSequencer(song)
for midi in (True,False):
 clip.is_midi_clip=midi
 assert seq.status()[0]=='SQ Bass' and seq.toggle_step(0,1).startswith('Native')
a=ast.parse(open('surface.py').read())
for node in ast.walk(a):
 if isinstance(node,ast.FunctionDef) and node.name in ('_right_button','_edit_selection'):exec(compile(ast.Module(body=[node],type_ignores=[]),'','exec'))
BUTTONS_C=range(40,48); BUTTONS_D=range(48,56);FADERS=1;STEPS=2
view=N(show_view=log.append,is_view_visible=lambda x:True)
x=N(_sequencer=seq,_pressed_buttons={},_play=True,_play_transport=False,_set_row=lambda x:None,song=lambda:song,application=lambda:N(view=view),_message=lambda m,**k:log.append(m))
for cc in range(40,56):_right_button(x,cc,True)
assert log[:3]==['Detail/Clip','fire','stop'] and len(log)==16
for dup in (True,False):_edit_selection(x,dup);assert 'Native SQ' in log[-1]
del clip.midi_clip_type
clip.is_midi_clip=True
clip.looping=True;clip.loop_start=0;clip.loop_end=8;clip.is_playing=False;clip.get_notes_extended=lambda *args:[]
seq.move_page(1);assert seq.page==1 and seq.status()[1]==2
class D: pass
d=D();d.parameters=list(range(19));e=D();e.parameters=[0,1]
import tempfile
tmp=tempfile.TemporaryDirectory()
m=DeviceMapping(tmp.name);m.refresh(d);m.move_page(2);assert m.learn(0,7)
m.refresh(e);assert m.page==0
m.refresh(d);assert m.page==2 and m.parameters[0]==7
d.parameters=[0,3];m.refresh(d);assert m.page==0
print('PASS')
p=N(name='Cutoff',original_name='Cutoff',is_enabled=True,is_quantized=False,min=0,max=127,value=0,default_value=60)
q=N(original_name='Attack')
r=N(original_name='Resonance')
d.parameters=[None,p,q,r];m.refresh(d)
m.cycle()
assert m.title=='Filter 1/2' and m.parameters[:2]==(p,r)
m.move_page(1);assert m.parameters[0]==q
m.cycle();assert not any(m.parameters)
assert m.learn(3,q)
m2=DeviceMapping(tmp.name);m2.refresh(d)
assert m2.mode==2 and m2.parameters[3] is q
m2.reset(3);m.refresh(e);m.refresh(d)
assert not m.learned(3)
m.cycle();assert m.parameters[:3]==(p,q,r)
move_parameter(p,1,True);assert p.value==.1
move_parameter(p,200);assert p.value==127
for node in ast.walk(a):
 if isinstance(node,ast.FunctionDef) and node.name in ('_lower_left_button','_learn_device_mapping','_selected_device'):
  exec(compile(ast.Module(body=[node],type_ignores=[]),'','exec'))
BUTTONS_B=range(32,40);TRACK_BUTTONS=2;ACTIONS=1;ENCODERS=3
x._device_mode=True;x._mapping=m;x._picker=x._native_browser_device=None
x._set_row=lambda *args,**kw:None
x._refresh_device_mapping=lambda:None
x._selected_device=lambda:d
on_off=lambda v:str(v)
d.name="Test"
_lower_left_button(x,0);assert _selected_device(x)==d
_lower_left_button(x,0);assert m.locked is None
_lower_left_button(x,2);assert m.fine
x._pressed_buttons={34}
_learn_device_mapping(x,0);assert p.value==60
_lower_left_button(x,1);assert m.mode==1
path=pathlib.Path(m.path);path.write_text("broken")
m3=DeviceMapping(tmp.name);m3.refresh(d);m3.learn(0,q)
assert m3.error and path.read_text()=="broken"
print("v3.4 mapping, gestures, disk round trip & corrupt profile PASS")
