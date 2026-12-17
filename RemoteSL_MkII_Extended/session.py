import math

import Live
from ableton.v2.base import liveobj_valid


WIDTH = 8
STEP_COUNT = 16
RESOLUTIONS = (("1/32", 0.125), ("1/16", 0.25), ("1/8", 0.5), ("1/4", 1.0))
PITCH_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
STEP_TOLERANCE = 0.00001


def pressed_clip(slot, pressed):
    if liveobj_valid(slot):
        slot.set_fire_button_state(pressed)


def valid_session_midi_slot(song):
    track = song.view.selected_track
    slot = song.view.highlighted_clip_slot
    if (liveobj_valid(track) and track.has_midi_input and not track.is_frozen
            and liveobj_valid(slot) and slot.canonical_parent == track):
        return slot
    return None


def clip_length_beats(song, bars):
    return bars * song.signature_numerator * 4.0 / song.signature_denominator


try:
    from ableton.v3.live.util import is_step_sequencer_clip as _is_step
except ImportError:
    _is_step = None


def native_step(clip):
    if not liveobj_valid(clip) or getattr(clip, "is_audio_clip", False):
        return False
    kind = getattr(getattr(Live.Clip, "MidiClipType", None), "step_sequencer", None)
    if kind is not None and getattr(clip, "midi_clip_type", None) == kind:
        return True
    return bool(_is_step and _is_step(clip))


def clip_name(clip):
    if native_step(clip):
        return "SQ " + (clip.name or "Step")
    return clip.name or ("MIDI Clip" if clip.is_midi_clip else "Audio Clip")


def clip_status(slot):
    if not liveobj_valid(slot):
        return ""
    if slot.is_triggered:
        return "Queue"
    if slot.is_recording:
        return "Rec"
    if slot.is_playing:
        return "Play"
    if slot.has_clip:
        return clip_name(slot.clip)
    if slot.controls_other_clips:
        return "Group"
    return ""


class ClipLauncher:
    def __init__(self, song, set_highlight):
        self._song = song
        self._set_highlight = set_highlight
        self.scene_offset = 0
        self.scene_bank = 0
        self._held_slots = {}
        self._highlight = None

    def move(self, delta):
        self.scene_offset += delta
        self.clamp()

    def clamp(self):
        count = len(self._song.scenes)
        self.scene_offset = max(0, min(self.scene_offset, count - 2))
        self.scene_bank = min(self.scene_bank, max(0, (count - 1) // WIDTH * WIDTH))

    def set_highlight(self, enabled, track_offset):
        self.clamp()
        width = min(WIDTH, len(self._song.visible_tracks) - track_offset)
        height = min(2, len(self._song.scenes) - self.scene_offset)
        box = ((track_offset, self.scene_offset, width, height)
               if enabled and width > 0 and height > 0 else (-1, -1, -1, -1))
        if box != self._highlight:
            self._set_highlight(*box, False)
            self._highlight = box

    def invalidate_highlight(self):
        self._highlight = None

    def row(self, tracks, row_index):
        scene_index = self.scene_offset + row_index
        visible = self._song.visible_tracks
        return tuple(
            track.clip_slots[scene_index]
            if liveobj_valid(track) and track in visible and scene_index < len(track.clip_slots)
            else None
            for track in tracks
        )

    def launch(self, cc, tracks, row, index):
        slot = self.row(tracks, row)[index]
        if liveobj_valid(slot):
            pressed_clip(slot, True)
            self._held_slots[cc] = slot

    def release(self, cc):
        if cc in self._held_slots:
            pressed_clip(self._held_slots.pop(cc), False)
            return True
        return False

    def release_all(self):
        for cc in tuple(self._held_slots):
            self.release(cc)

    def scene_page(self, delta):
        self.scene_bank = max(0, self.scene_bank + delta * WIDTH)
        self.clamp()

    def visible_scenes(self):
        return tuple(self._song.scenes)[self.scene_bank:self.scene_bank + WIDTH]

    def launch_scene(self, index):
        scenes = self.visible_scenes()
        if index < len(scenes):
            scenes[index].fire()


class StepSequencer:
    def __init__(self, song):
        self._song = song
        self._slot = None
        self.page = 0
        self.pitch = 36
        self.resolution = 1
        self.velocity = 100

    @property
    def pitch_name(self):
        return "%s%d" % (PITCH_NAMES[self.pitch % 12], self.pitch // 12 - 2)

    @property
    def resolution_name(self):
        return RESOLUTIONS[self.resolution][0]

    @property
    def step_length(self):
        return RESOLUTIONS[self.resolution][1]

    def _selected_slot(self):
        slot = valid_session_midi_slot(self._song)
        if slot != self._slot:
            self._slot = slot
            self.page = 0
        return slot

    def native_slot(self):
        slot = self._selected_slot()
        if liveobj_valid(slot) and slot.has_clip and native_step(slot.clip):
            return slot
        return None

    def clip(self):
        slot = self._selected_slot()
        if liveobj_valid(slot) and slot.has_clip and not native_step(slot.clip) and slot.clip.is_midi_clip:
            return slot.clip
        return None

    def select_pitch(self, pitch, velocity=None):
        self.pitch = max(0, min(127, pitch))
        if velocity is not None:
            self.velocity = max(1, min(127, velocity))

    def change_resolution(self, delta):
        old_length = self.step_length
        self.resolution = max(0, min(len(RESOLUTIONS) - 1, self.resolution + delta))
        self.page = int(self.page * old_length / self.step_length)
        self.move_page(0)

    def _region(self, clip):
        start = clip.loop_start if clip.looping else clip.start_marker
        end = clip.loop_end if clip.looping else clip.end_marker
        page_width = STEP_COUNT * self.step_length
        pages = max(1, math.ceil((end - start - STEP_TOLERANCE) / page_width))
        self.page = min(self.page, pages - 1)
        return start + self.page * page_width, end, pages

    def move_page(self, delta):
        clip = self.clip()
        if liveobj_valid(clip):
            self.page = max(0, self.page + delta)
            self._region(clip)

    def _notes(self, clip, start, duration):
        return clip.get_notes_extended(self.pitch, 1, start - STEP_TOLERANCE,
                                       duration + STEP_TOLERANCE)

    def toggle_step(self, index, bars):
        slot = self._selected_slot()
        if not liveobj_valid(slot):
            return "Select a Session slot on an unfrozen MIDI track"
        if not slot.has_clip:
            # A new clip must include the full first page, even in a short time signature.
            length = max(clip_length_beats(self._song, bars), STEP_COUNT * self.step_length)
            slot.create_clip(length)
            self._song.view.detail_clip = slot.clip
        clip = slot.clip
        if native_step(clip):
            return "Native Step Sequencer: edit steps in Live"
        if not clip.is_midi_clip:
            return "Select a MIDI clip"
        if clip.is_recording:
            return "Stop recording before editing steps"
        start, end, _ = self._region(clip)
        position = start + index * self.step_length
        if position >= end - STEP_TOLERANCE:
            return "Step is beyond the clip range"
        note_ids = tuple(
            note.note_id for note in self._notes(clip, position, self.step_length)
            if abs(note.start_time - position) < STEP_TOLERANCE
        )
        if note_ids:
            clip.remove_notes_by_id(note_ids)
        else:
            length = min(self.step_length, end - position)
            note = Live.Clip.MidiNoteSpecification(
                pitch=self.pitch, start_time=position, duration=length,
                velocity=float(self.velocity), mute=False,
            )
            clip.add_new_notes((note,))
        return None

    def status(self):
        slot = self.native_slot()
        if slot is not None:
            self.page = 0
            return clip_name(slot.clip), 1, (False,) * STEP_COUNT, (False,) * STEP_COUNT, -1
        clip = self.clip()
        if not liveobj_valid(clip):
            empty_slot = liveobj_valid(self._slot) and not self._slot.has_clip
            prompt = ("Press a step to create a MIDI clip" if empty_slot
                      else "Select a MIDI Session slot")
            return prompt, 1, (empty_slot,) * STEP_COUNT, (False,) * STEP_COUNT, -1
        start, end, pages = self._region(clip)
        length = self.step_length
        duration = min(STEP_COUNT * length, end - start)
        enabled = tuple(start + index * length < end - STEP_TOLERANCE
                        for index in range(STEP_COUNT))
        filled = [False] * STEP_COUNT
        if duration > STEP_TOLERANCE:
            for note in self._notes(clip, start, duration):
                index = round((note.start_time - start) / length)
                if (0 <= index < STEP_COUNT and enabled[index]
                        and abs(note.start_time - (start + index * length)) < STEP_TOLERANCE):
                    filled[index] = True
        position = clip.playing_position if clip.is_playing else start - 1.0
        playhead = math.floor((position - start) / length)
        return clip_name(clip), pages, enabled, tuple(filled), playhead
