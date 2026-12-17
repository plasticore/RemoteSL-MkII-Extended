import os
import re
import subprocess
import sys
import time
import traceback

import Live
from _Generic.Devices import number_of_parameter_banks
from ableton.v2.base import liveobj_valid
from RemoteSL.RemoteSL import RemoteSL as FactoryRemoteSL
from RemoteSL.consts import (
    ALL_LEDS_OFF_MESSAGE,
    CC_STATUS,
    PAD_TRANSLATION,
    SL_MIDI_CHANNEL,
    WELCOME_SYSEX_MESSAGE,
    fx_forwarded_ccs,
)

from .device_mapping import DeviceMapping, dial_delta, move_parameter
from .display import LCD, LCD_PREFIX, ascii_text, cells
from .presets import PresetPicker
from .session import (
    STEP_COUNT,
    WIDTH,
    ClipLauncher,
    StepSequencer,
    clip_length_beats,
    clip_status,
    native_step,
    valid_session_midi_slot,
)


POTS = range(8, 16)
FADER_CCS = range(16, 24)
BUTTONS_A = range(24, 32)
BUTTONS_B = range(32, 40)
BUTTONS_C = range(40, 48)
BUTTONS_D = range(48, 56)
ENCODER_CCS = range(56, 64)
TRANSPORT_LOCK = 79
SPEED_DIAL = 102
ACTIONS, ENCODERS, TRACK_BUTTONS, MIXER_POTS, PADS = range(80, 85)
FADERS, RIGHT_UP, RIGHT_DOWN = range(85, 88)
P1_UP, P1_DOWN, P2_UP, P2_DOWN = range(88, 92)
LAYER_SELECTORS = (MIXER_POTS, PADS)
LAUNCHER, MIX_TRACKS, TRANSPORT, STEPS = ("launcher", "mix_tracks", "transport", "steps")
MUTE_MODIFIER, SOLO_MODIFIER = 54, 55
TOUCH_ROWS = {108: ENCODERS, 109: MIXER_POTS, 110: FADERS}
TRANSPORT_CCS = dict(zip(range(72, 78), (0, 1, 2, 3, 5, 4)))
PASSTHROUGH_PADS = tuple((note, channel) for _, _, note, channel in PAD_TRANSLATION)
CLIP_LENGTH_BARS = (1, 2, 4, 8, 16)
COMMANDS = ("Undo", "Redo", "Delete", "Double", "New", "Window", "Metro", "Tap")
TRACK_COMMANDS = ("Mute", "Solo", "Arm", "Auto Arm", "Browse", "Device", "Dev <", "Dev >")
MIXER_LABELS = ("Volume", "Pan", "X-Fade", "Send 1", "Send 2", "Send 3", "Send 4", "Send 5")
VIEW_LABELS = ("Session", "Arrange", "Browser", "Clip", "Device", "Detail", "", "Back")
VIEWS = ("Session", "Arranger", "Browser", "Detail/Clip", "Detail/DeviceChain", "Detail")
TRANSPORT_LABELS = ("Rewind", "Forward", "Stop", "Play", "Loop", "Sess OVR")
SEQUENCE_LABELS = ("Pitch -", "Pitch +", "Grid -", "Grid +", "Page -", "Page +", "Fire", "Stop")
DEVICE_LABELS = ("Lock", "Layout", "Fine", "Window", "Browse", "Device", "Dev <", "Dev >")
ROW_DOUBLE_PRESS = 0.34


def on_off(value):
    return "On" if value else "Off"


def parameter_text(parameter):
    if not liveobj_valid(parameter):
        return ""
    text = ascii_text(parameter).strip()
    if len(text) > 8:
        decibels = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*dB", text)
        if decibels:
            return "%.1f dB" % float(decibels[1])
    return text or "%.2f" % parameter.value


class RemoteSLMkIIExtended(FactoryRemoteSL):
    """Control, Play and Device Mapping over Live's factory RemoteSL."""

    def __init__(self, c_instance):
        self._host = c_instance
        self._lcd = LCD(super().send_midi)
        self._leds = {}
        self._online = False
        self._boot_redraw_at = None
        self._refresh_at = 0.0
        self._left_row = ACTIONS
        self._right_row = LAUNCHER
        self._visible_side = "right"
        self._menu = None
        self._pressed_buttons = set()
        self._row_presses = {}
        self._layer_chord_active = False
        self._clip_length_index = 2
        self._picker = None
        self._native_browser_device = None
        self._transport_locked = False
        self._play_transport = False
        self._track_modifiers = []
        self._held = {}
        self._last_transport_press = {}
        self._messages = {}
        self._last_error = None
        self._play = False
        self._step_row = 0
        self._clip_row = 0
        self._device_mode = False
        self._mapping = DeviceMapping()
        self._midi_process = None
        self._speed_display = None
        super().__init__(c_instance)
        self._launcher = ClipLauncher(self.song(), c_instance.set_session_highlight)
        self._sequencer = StepSequencer(self.song())
        self._start_midi_reader()
        # Some host sessions open the ports before a refresh callback arrives.
        self.refresh_state()
        self._log("v3.4 Control, Play and Device Mapping loaded")

    def _log(self, message):
        self._host.log_message("RemoteSL MkII: " + message)

    def refresh_state(self):
        self._reset_feedback()
        self._reset_button_state()
        if hasattr(self, "_launcher"):
            self._launcher.invalidate_highlight()
        super().refresh_state()

    def _reset_feedback(self):
        self._lcd.reset()
        self._leds.clear()
        self._refresh_at = 0.0

    def _reset_button_state(self):
        self._held.clear()
        self._last_transport_press.clear()
        self._track_modifiers.clear()
        self._pressed_buttons.clear()
        self._row_presses.clear()
        self._layer_chord_active = False
        if hasattr(self, "_launcher"):
            self._launcher.release_all()

    def build_midi_map(self, midi_map_handle):
        if self._device_mode and not self._RemoteSL__automap_has_control:
            # The factory EffectController owns the native encoder map. Only omit it
            # while the eight encoders have user assignments in Device Mapping.
            handle = self._host.handle()
            effect = self._RemoteSL__effect_controller
            for component in self._RemoteSL__components:
                if component is not effect:
                    component.build_midi_map(handle, midi_map_handle)
            for cc in (*fx_forwarded_ccs, *ENCODER_CCS):
                Live.MidiMap.forward_midi_cc(handle, midi_map_handle, SL_MIDI_CHANNEL, cc)
            self._host.set_pad_translation(PAD_TRANSLATION)
        else:
            super().build_midi_map(midi_map_handle)
        if self._RemoteSL__automap_has_control:
            return
        for cc in (*POTS, *BUTTONS_B, *TOUCH_ROWS, SPEED_DIAL):
            Live.MidiMap.forward_midi_cc(
                self._host.handle(), midi_map_handle, SL_MIDI_CHANNEL, cc
            )
        # Movement also selects its display when touch-select is disabled on the unit.
        self._forward_motion(self._bank_tracks(), FADER_CCS, midi_map_handle)
        if not self._device_mode:
            self._forward_motion(self._device_parameters(), ENCODER_CCS, midi_map_handle)
        for note, channel in PASSTHROUGH_PADS:
            Live.MidiMap.forward_midi_note(
                self._host.handle(), midi_map_handle, channel, note, False
            )

    def _forward_motion(self, assignments, cc_numbers, midi_map_handle):
        for assignment, cc in zip(assignments, cc_numbers):
            # The factory script already forwards unassigned controls.
            if liveobj_valid(assignment):
                Live.MidiMap.forward_midi_cc(
                    self._host.handle(), midi_map_handle, SL_MIDI_CHANNEL, cc, False
                )

    def send_midi(self, message):
        # The stock mixer and display send feedback for a different button layout.
        if message[:12] == LCD_PREFIX + (1,):
            return
        if len(message) == 3 and message[0] == CC_STATUS + SL_MIDI_CHANNEL:
            cc = message[1]
            if 24 <= cc <= 55 or 80 <= cc <= 91 or cc == 76:
                return
            if self._device_mode and 112 <= cc <= 127:
                return
        super().send_midi(message)
        if message == WELCOME_SYSEX_MESSAGE or message == ALL_LEDS_OFF_MESSAGE:
            self._reset_feedback()
        if message == WELCOME_SYSEX_MESSAGE:
            self._online = True
            self._boot_redraw_at = time.monotonic() + 0.45

    def _keep_button_routing(self):
        # On the 25SL MkII the firmware lock suppresses D7 and D8. Keep it in
        # unlocked MIDI routing and implement the Transport toggle in Live.
        super().send_midi((CC_STATUS + SL_MIDI_CHANNEL, TRANSPORT_LOCK, 0))

    def receive_midi(self, message):
        if not message:
            return
        if message[0] == 0xF0:
            message = tuple(message)
            super().receive_midi(message)
            # The host's ONLINE command and the controller's reply use the same header.
            if (len(message) == 13 and message[1:6] == (0, 32, 41, 3, 3)
                    and message[8:11] == (4, 0, 1)):
                self._online = message[11] == 1
                self._transport_locked = False
                self._play_transport = False
                if self._right_row in (TRANSPORT, MIX_TRACKS):
                    self._set_row(STEPS if self._play else LAUNCHER)
                self._reset_button_state()
                self._reset_feedback()
                if self._online:
                    self._keep_button_routing()
                else:
                    self._launcher.set_highlight(False, 0)
                self._boot_redraw_at = time.monotonic() + 0.45 if self._online else None
                self._log("hardware " + ("online" if self._online else "offline"))
            return
        if len(message) != 3:
            return
        if self._RemoteSL__automap_has_control:
            return
        status, number, value = message
        pad_press = status == 0x90 + SL_MIDI_CHANNEL and value > 0 and 36 <= number <= 43
        if not pad_press and status != CC_STATUS + SL_MIDI_CHANNEL:
            return
        try:
            # Apply any earlier key press before handling a pad or writing a step.
            self._read_midi_events()
            if not pad_press:
                self._receive_cc(number, value)
            elif self._play and not self._device_mode:
                self._sequencer.select_pitch(number, value)
                self._set_row(STEPS)
            elif not self._device_mode:
                self._set_row(PADS)
        except (RuntimeError, AttributeError, ValueError, TypeError, IndexError,
                Live.Base.LimitationError) as error:
            self._report_error("Pad" if pad_press else "CC %d" % number, error)

    def _receive_cc(self, cc, value):
        # Bit 6 may be set on dedicated transport events; bit 0 is the button state.
        pressed = bool(value & 1)
        if cc == TRANSPORT_LOCK:
            if pressed:
                self._toggle_transport()
            self._keep_button_routing()
            return
        if cc == SPEED_DIAL:
            self._turn_speed_dial(dial_delta(value))
            return
        if cc in POTS:
            self._set_row(MIXER_POTS)
            self._set_track_parameter(cc - POTS.start, value)
            return
        elif cc in FADER_CCS:
            self._set_row(FADERS)
            return
        elif cc in ENCODER_CCS:
            self._set_row(ENCODERS, keep_menu=True)
            if self._device_mode:
                self._refresh_device_mapping()
                parameter = self._mapping.parameters[cc - ENCODER_CCS.start]
                move_parameter(parameter, dial_delta(value), self._mapping.fine)
                self._update_encoder_rings()
            return
        elif cc in TOUCH_ROWS:
            if value & 0x40 and (value & 0x3F) < WIDTH:
                self._set_row(TOUCH_ROWS[cc], keep_menu=True)
            return

        if cc in TRANSPORT_CCS:
            cc = BUTTONS_D.start + TRANSPORT_CCS[cc]
        # ACTIONS is forwarded by both of the stock components on Live 12.4.
        # Process one transition even if both handlers deliver the same message.
        if pressed == (cc in self._pressed_buttons):
            return
        if pressed:
            self._pressed_buttons.add(cc)
        else:
            self._pressed_buttons.discard(cc)
        if cc in LAYER_SELECTORS:
            self._layer_row_select(cc, pressed)
        elif cc in (RIGHT_UP, RIGHT_DOWN) and pressed:
            self._right_row_select(cc)
        elif cc in BUTTONS_C or cc in BUTTONS_D:
            self._right_button(cc, pressed)
        elif cc in BUTTONS_A and pressed:
            self._upper_left_button(cc - BUTTONS_A.start)
        elif cc in BUTTONS_B and pressed:
            self._lower_left_button(cc - BUTTONS_B.start)
        elif ACTIONS <= cc <= FADERS and pressed:
            self._choose_row(cc)
        elif cc in (P1_UP, P1_DOWN) and pressed:
            self._page_left(cc)
        elif cc in (P2_UP, P2_DOWN) and pressed:
            super().receive_midi((CC_STATUS + SL_MIDI_CHANNEL, cc, 1))
            if not self._play:
                self._set_row(MIX_TRACKS if self._transport_locked else LAUNCHER)
            else:
                self._set_row(FADERS)
            self._update_session_highlight()

    def _toggle_transport(self):
        self._held.clear()
        self._last_transport_press.clear()
        if self._play:
            self._play_transport = not self._play_transport
            if self._play_transport:
                self._step_row = 1
            self._set_row(STEPS)
            self._messages.pop("right", None)
            self.show_message("Play Transport " + on_off(self._play_transport))
            return

        self._transport_locked = not self._transport_locked
        locked = self._transport_locked
        self._track_modifiers.clear()
        self._launcher.release_all()
        self._set_row(MIX_TRACKS if locked else LAUNCHER)
        self._update_session_highlight()
        self._message("Transport: On   C: Arm   Hold D7/D8: Mute/Solo" if locked
                      else "Transport: Off", side="right")

    def _layer_row_select(self, cc, pressed):
        held = self._pressed_buttons.intersection(LAYER_SELECTORS)
        if pressed:
            if len(held) == 2 and not self._layer_chord_active:
                self._layer_chord_active = True
                self._toggle_play()
        elif self._layer_chord_active:
            if not held:
                self._layer_chord_active = False
        else:
            self._choose_row(cc)

    def _right_row_select(self, cc):
        down = cc == RIGHT_DOWN
        if self._play:
            self._page_steps(1 if down else -1)
        elif self._transport_locked:
            self._set_row(TRANSPORT if down else MIX_TRACKS)
        else:
            self._launcher.move(1 if down else -1)
            self._clip_row = 0
            self._set_row(LAUNCHER)
            self._update_session_highlight()

    def _toggle_play(self):
        self._play = not self._play
        self._play_transport = False
        if self._device_mode:
            self._toggle_device_mapping()
        self._launcher.release_all()
        self._held.clear()
        self._track_modifiers.clear()
        self._last_transport_press.clear()
        self._row_presses.clear()
        self._set_row(ACTIONS)
        if self._play:
            self._set_row(STEPS)
        else:
            self._set_row(MIX_TRACKS if self._transport_locked else LAUNCHER)
        self._update_session_highlight()
        self.show_message("Play / Step Sequencer" if self._play else "Control")

    def _right_button(self, cc, pressed):
        if not pressed and self._launcher.release(cc):
            return
        lower = cc in BUTTONS_D
        index = cc - (BUTTONS_D.start if lower else BUTTONS_C.start)
        if not lower and FADERS in self._pressed_buttons:
            if pressed:
                self._select_banked_track(index)
                self._set_row(FADERS)
            return
        if self._play:
            if self._play_transport and lower and index < len(TRANSPORT_LABELS):
                self._run_transport(index, pressed)
            elif pressed:
                self._step_row = int(lower)
                self._set_row(STEPS)
                native = self._sequencer.native_slot()
                if native is not None:
                    if not lower and index == 0:
                        self.song().view.detail_clip = native.clip
                        self.application().view.show_view("Detail/Clip")
                    elif not lower and index == 1:
                        native.fire()
                    elif not lower and index == 2:
                        native.stop()
                    else:
                        self._message("Edit native steps in Live | C1 opens Clip View", side="right")
                    return
                message = self._sequencer.toggle_step(index + WIDTH * self._step_row,
                                                      CLIP_LENGTH_BARS[self._clip_length_index])
                if message:
                    self._message(message, side="right")
            return
        if not self._transport_locked:
            if pressed:
                self._clip_row = int(lower)
                self._set_row(LAUNCHER)
                self._launcher.launch(cc, self._bank_tracks(), self._clip_row, index)
            return
        if cc in (MUTE_MODIFIER, SOLO_MODIFIER):
            if pressed:
                self._track_modifiers.append(cc)
                self._set_row(MIX_TRACKS)
                self._messages.pop("right", None)
            elif cc in self._track_modifiers:
                self._track_modifiers.remove(cc)
            return
        if lower:
            self._run_transport(index, pressed)
        elif pressed:
            self._set_row(MIX_TRACKS)
            track = self._bank_tracks()[index]
            self._toggle_track_state(track, self._track_action(), side="right")

    def _track_action(self):
        if self._track_modifiers:
            return "mute" if self._track_modifiers[-1] == MUTE_MODIFIER else "solo"
        return "arm"

    def _run_transport(self, action, pressed):
        if pressed:
            if self._play:
                self._step_row = 1
                self._set_row(STEPS)
                self._messages.pop("right", None)
            else:
                self._set_row(TRANSPORT)
        self._transport(action, pressed)

    def _page_steps(self, direction):
        self._sequencer.move_page(direction)
        self._step_row = 0
        self._set_row(STEPS)
        self._messages.pop("right", None)

    def _step_page_directions(self):
        return self._sequencer.page > 0, self._sequencer.page + 1 < self._sequence_state[1]

    def _upper_left_button(self, index):
        if self._device_mode:
            self._learn_device_mapping(index)
        elif self._play:
            self._set_row(ACTIONS)
            self._launcher.launch_scene(index)
        else:
            self._set_row(ACTIONS, keep_menu=True)
            self._run_command(index)

    def _lower_left_button(self, index):
        self._set_row(TRACK_BUTTONS, keep_menu=True)
        if self._device_mode:
            m = self._mapping
            if self._picker is None and self._native_browser_device is None and index < 3:
                self._refresh_device_mapping()
                if index == 0:
                    m.locked = None if liveobj_valid(m.locked) else self._selected_device()
                    self._message("Locked: " + m.locked.name if liveobj_valid(m.locked) else "Follow selection")
                elif index == 1:
                    m.cycle()
                    self._set_row(ENCODERS)
                    self._message(m.error or m.title)
                else:
                    m.fine = not m.fine
                    self._message("Fine x0.1" if m.fine else "Normal sensitivity")
            elif index >= 6 and liveobj_valid(m.locked) and self._picker is None and self._native_browser_device is None:
                self._message("Unlock with B1 before switching devices")
            elif self._picker is not None or self._native_browser_device is not None or index >= 4:
                self._run_track_command(index)
            elif index == 3:
                self._toggle_plugin_window()
        elif self._play:
            self._sequence_command(index)
        else:
            self._run_track_command(index)

    def _sequence_command(self, index):
        seq = self._sequencer
        if index < 6 and seq.native_slot() is not None:
            self._message("Native SQ: C1 View / C2 Fire / C3 Stop", side="right")
            return
        if index < 2:
            seq.select_pitch(seq.pitch + (-1 if index == 0 else 1))
        elif index < 4:
            seq.change_resolution(-1 if index == 2 else 1)
        elif index < 6:
            self._page_steps(-1 if index == 4 else 1)
        elif index == 6:
            slot = valid_session_midi_slot(self.song())
            if liveobj_valid(slot) and slot.has_clip:
                slot.fire()
        else:
            self.song().stop_playing()
        if index < 4:
            self._set_row(STEPS)

    def update_display(self):
        super().update_display()
        if not self._online:
            self._read_midi_events()
            return
        try:
            now = time.monotonic()
            self._read_midi_events()
            self._repeat_transport(now)
            if self._boot_redraw_at is not None and now >= self._boot_redraw_at:
                # Firmware can finish switching its display after acknowledging ONLINE.
                self._boot_redraw_at = None
                self._reset_feedback()
            if now < self._refresh_at:
                return
            self._refresh_at = now + 0.08
            self._update_browse()
            self._update_session_highlight()
            self._sequence_state = self._sequencer.status() if self._play else None
            if self._device_mode:
                self._refresh_device_mapping()
                self._update_encoder_rings()
            self._update_lcd(now)
            self._update_leds(now)
        except (RuntimeError, AttributeError, ValueError, TypeError, IndexError,
                Live.Base.LimitationError) as error:
            self._held.clear()
            self._report_error("refresh", error)

    def disconnect(self):
        self._stop_midi_reader()
        self._reset_button_state()
        self._launcher.set_highlight(False, 0)
        self._exit_browse()
        super().disconnect()

    def _report_error(self, context, error):
        text = "%s: %s" % (context, error)
        now = time.monotonic()
        if self._last_error and self._last_error[0] == text and now - self._last_error[1] < 2.0:
            return
        self._last_error = (text, now)
        self._log(text + "\n" + traceback.format_exc())
        self._message(str(error) or "Operation unavailable")

    def _message(self, message, side="left"):
        self._messages[side] = (time.monotonic() + 1.7, message)
        self.show_message(message)

    def _set_row(self, row, keep_menu=False):
        self._speed_display = None
        if row in (ACTIONS, ENCODERS, TRACK_BUTTONS, MIXER_POTS, PADS):
            changed = self._left_row != row
            if changed:
                self._messages.pop("left", None)
            if changed or not keep_menu:
                self._menu = None
                self._exit_browse()
            self._left_row = row
            self._visible_side = "left"
        else:
            if self._right_row != row:
                self._messages.pop("right", None)
            self._right_row = row
            self._visible_side = "right"

    def _choose_row(self, row):
        if self._menu == "length" and row == ACTIONS:
            self._set_row(ACTIONS)
            self._messages.pop("left", None)
            return
        if row == ENCODERS:
            now = time.monotonic()
            last = self._row_presses.pop(row, None)
            if last is not None and now - last <= ROW_DOUBLE_PRESS:
                self._toggle_device_mapping()
                return
            self._row_presses[row] = now
        same_row = self._visible_side == "left" and row == self._left_row
        can_open_menu = not self._play and not self._device_mode and self._menu is None
        self._set_row(row)
        if same_row and can_open_menu:
            self._menu = {ACTIONS: "length", TRACK_BUTTONS: "views"}.get(row)

    def _page_left(self, cc):
        self._speed_display = None
        self._visible_side = "left"
        direction = 1 if cc == P1_UP else -1
        if self._picker is not None:
            self._picker.move(direction)
        elif self._device_mode:
            self._set_row(ENCODERS)
            self._refresh_device_mapping()
            self._mapping.move_page(direction)
            self.show_message(self._mapping.title)
        elif self._play and self._left_row != ENCODERS:
            self._set_row(ACTIONS)
            self._launcher.scene_page(direction)
        elif self._left_row == ACTIONS:
            self._menu = "length"
            self._messages.pop("left", None)
            self._clip_length_index = max(
                0, min(len(CLIP_LENGTH_BARS) - 1, self._clip_length_index + direction)
            )
        elif self._left_row == TRACK_BUTTONS:
            self._menu = "views"
            self._messages.pop("left", None)
        else:
            self._set_row(ENCODERS)
            super().receive_midi((CC_STATUS + SL_MIDI_CHANNEL, cc, 1))

    def _start_midi_reader(self):
        reader = os.path.join(os.path.dirname(__file__), "speed-dial-macos")
        if sys.platform != "darwin" or not os.path.isfile(reader):
            return
        try:
            self._midi_process = subprocess.Popen(
                [reader, "--keybed"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            os.set_blocking(self._midi_process.stdout.fileno(), False)
        except (OSError, AttributeError) as error:
            self._stop_midi_reader()
            self._log("MIDI reader: " + str(error))

    def _stop_midi_reader(self):
        process = self._midi_process
        self._midi_process = None
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
        process.stdout.close()

    def _read_midi_events(self):
        process = self._midi_process
        if process is None:
            return
        try:
            data = os.read(process.stdout.fileno(), 65536)
        except BlockingIOError:
            return
        except OSError as error:
            self._stop_midi_reader()
            self._log("MIDI reader: " + str(error))
            return
        if not data:
            self._stop_midi_reader()
            return
        if not self._online or self._RemoteSL__automap_has_control:
            return
        if self._play:
            pitch = next((value & 0x7F for value in reversed(data) if value & 0x80), None)
            if pitch is not None:
                self._sequencer.select_pitch(pitch)
                self._set_row(STEPS)
        self._turn_speed_dial(sum(dial_delta(value) for value in data if value < 0x80))

    def _turn_speed_dial(self, delta):
        if not delta:
            return
        song = self.song()
        parameter = song.view.selected_parameter
        if liveobj_valid(parameter):
            move_parameter(parameter, delta)
            value = parameter_text(parameter) if parameter.is_enabled else "Unavailable"
            self._speed_display = (time.monotonic() + 1.4, parameter.name, value)
        else:
            song.tempo = max(20.0, min(999.0, song.tempo + delta))
            self._speed_display = (time.monotonic() + 1.4, "Tempo", "%.1f BPM" % song.tempo)

    def _toggle_device_mapping(self):
        self._device_mode = not self._device_mode
        self._set_row(ENCODERS)
        self._messages.pop("left", None)
        self._refresh_device_mapping()
        self._reset_feedback()
        self.request_rebuild_midi_map()
        self.show_message("Device Mapping" if self._device_mode else ("Play" if self._play else "Control"))

    def _refresh_device_mapping(self):
        self._mapping.refresh(self._selected_device())

    def _learn_device_mapping(self, index):
        self._set_row(ACTIONS)
        self._refresh_device_mapping()
        if BUTTONS_B.start + 2 in self._pressed_buttons:
            p = self._mapping.parameters[index]
            if liveobj_valid(p) and p.is_enabled and not p.is_quantized:
                p.value = p.default_value
                self._message("Reset: " + p.name)
            else:
                self._message("No continuous parameter to reset")
            return
        if ENCODERS in self._pressed_buttons:
            self._mapping.reset(index)
            self._row_presses.pop(ENCODERS, None)
            self._message("Encoder %d: Default mapping" % (index + 1))
        elif self._mapping.learn(index, self.song().view.selected_parameter):
            parameter = self._mapping.parameters[index]
            self._message("Encoder %d: %s" % (index + 1, parameter.name))
        else:
            self._message("Select a parameter of this device in Live")
        if self._mapping.error:
            self._message(self._mapping.error)

    def _update_encoder_rings(self):
        for index, parameter in enumerate(self._mapping.parameters):
            position = 0
            if liveobj_valid(parameter) and parameter.max > parameter.min:
                position = 1 + round(10 * (parameter.value - parameter.min) / (parameter.max - parameter.min))
            self._send_led(120 + index, 0)
            self._send_led(112 + index, position)

    def _update_session_highlight(self):
        offset = self._RemoteSL__mixer_controller._MixerController__strip_offset
        self._launcher.set_highlight(not self._play and not self._transport_locked, offset)

    def _run_command(self, index):
        song = self.song()
        if index == 0:
            if song.can_undo:
                song.undo()
                self._message("Undo")
        elif index == 1:
            if song.can_redo:
                song.redo()
                self._message("Redo")
        elif index in (2, 3):
            self._edit_selection(duplicate=index == 3)
        elif index == 4:
            self._menu = None
            self._create_clip()
        elif index == 5:
            self._toggle_plugin_window()
        elif index == 6:
            song.metronome = not song.metronome
            self._message("Metronome " + on_off(song.metronome))
        else:
            song.tap_tempo()
            self._message("Tap Tempo")

    def _run_track_command(self, index):
        if self._picker is not None or self._native_browser_device is not None:
            self._browse_command(index)
            return
        if self._menu == "views":
            if index < len(VIEWS):
                if index < 2:
                    self.application().view.show_view(VIEWS[index])
                else:
                    self._toggle_view(VIEWS[index])
            elif index == 7:
                self._menu = None
            return

        song = self.song()
        track = song.view.selected_track
        device = self._selected_device()
        if index == 3:
            song.session_automation_record = not song.session_automation_record
            self._message("Automation Arm " + on_off(song.session_automation_record))
        elif index == 4:
            self._enter_browse(device)
        elif index == 5:
            switch = self._device_switch(device)
            if liveobj_valid(switch) and switch.is_enabled:
                switch.value = switch.min if switch.value > switch.min else switch.max
                self._message("%s  %s" % (device.name, on_off(switch.value > switch.min)))
            else:
                self._message("Select a device")
        elif index in (6, 7):
            self._select_adjacent_device(-1 if index == 6 else 1)
        elif index < 3:
            self._toggle_track_state(track, ("mute", "solo", "arm")[index])

    def _track_state(self, track, action):
        if not liveobj_valid(track) or track == self.song().master_track:
            return None
        if action == "arm" and (not track.can_be_armed or track.is_frozen):
            return None
        return getattr(track, action)

    def _toggle_track_state(self, track, action, side="left"):
        state = self._track_state(track, action)
        if state is None:
            return
        song = self.song()
        if not state and action == "arm" and song.exclusive_arm:
            for other in song.tracks:
                if other != track and other.can_be_armed and other.arm:
                    other.arm = False
        elif not state and action == "solo" and song.exclusive_solo:
            for other in (*song.tracks, *song.return_tracks):
                if other != track and other.solo:
                    other.solo = False
        setattr(track, action, not state)
        self._message("%s  %s %s" % (track.name, action.title(), on_off(not state)), side)

    def _selected_device(self):
        if self._device_mode and liveobj_valid(self._mapping.locked):
            return self._mapping.locked
        track = self.song().view.selected_track
        if liveobj_valid(track):
            device = track.view.selected_device
            if liveobj_valid(device) and device != track.mixer_device:
                return device
        return None

    @staticmethod
    def _device_switch(device):
        if liveobj_valid(device) and device.parameters:
            parameter = device.parameters[0]
            if parameter.is_quantized:
                return parameter
        return None

    def _select_adjacent_device(self, direction):
        track = self.song().view.selected_track
        if not liveobj_valid(track):
            return
        selected = self._selected_device()
        parent = selected.canonical_parent if liveobj_valid(selected) else track
        devices = tuple(device for device in parent.devices if device != track.mixer_device)
        if not devices:
            self._message("No device on this track")
            return
        if selected in devices:
            index = max(0, min(len(devices) - 1, devices.index(selected) + direction))
        else:
            index = 0 if direction > 0 else len(devices) - 1
        device = devices[index]
        self.song().view.select_device(device)
        self._message(device.name)

    def _toggle_view(self, name):
        view = self.application().view
        if view.is_view_visible(name):
            view.hide_view(name)
        else:
            view.show_view(name)

    def _toggle_plugin_window(self):
        device = self._selected_device()
        editor_open = getattr(device, "is_editor_open", None)
        if editor_open is not None:
            device.is_editor_open = not editor_open
            self._message("Plug-in window " + on_off(not editor_open))
        else:
            self._toggle_view("Detail/DeviceChain")
            self._message("Device View")

    def _enter_browse(self, device):
        if not liveobj_valid(device):
            self._message("Select a device to browse")
            return
        app = self.application()
        picker = PresetPicker(app.browser, device)
        self._messages.pop("left", None)
        if picker.groups:
            self._picker = picker
        else:
            if not app.view.browse_mode:
                app.view.toggle_browse()
            if app.view.browse_mode:
                self._native_browser_device = device
            else:
                self._message("No presets exposed for this device")

    def _browse_command(self, index):
        picker = self._picker
        if picker is None:
            if index < 2:
                view = self.application().view
                navigation = Live.Application.Application.View.NavDirection
                direction = navigation.up if index == 0 else navigation.down
                view.scroll_view(direction, "Browser", False)
            elif index == 7:
                self._message("Press Enter in Live to load")
            else:
                self._exit_browse()
            return
        if index < 2:
            picker.move(-1 if index == 0 else 1)
        elif index in (2, 3):
            picker.choosing_group = index == 2
        elif index == 7:
            name = picker.name
            picker.load()
            self._picker = None
            self._message("Loaded " + name)
        else:
            self._exit_browse()

    def _update_browse(self):
        if self._picker is not None and self._picker.device != self._selected_device():
            self._picker = None
        if self._native_browser_device is not None and not self.application().view.browse_mode:
            self._native_browser_device = None

    def _exit_browse(self):
        self._picker = None
        if self._native_browser_device is not None:
            device = self._native_browser_device
            self._native_browser_device = None
            app = self.application()
            if app.view.browse_mode and app.browser.hotswap_target == device:
                app.view.toggle_browse()

    def _track_parameters(self):
        song = self.song()
        track = song.view.selected_track
        mixer = track.mixer_device
        sends = () if track == song.master_track else tuple(mixer.sends)[:5]
        return (mixer.volume, mixer.panning, None) + sends + (None,) * (5 - len(sends))

    def _set_track_parameter(self, index, value):
        track = self.song().view.selected_track
        if index == 2:
            if track != self.song().master_track:
                track.mixer_device.crossfade_assign = min(2, value * 3 // 128)
            return
        parameter = self._track_parameters()[index]
        if liveobj_valid(parameter) and parameter.is_enabled:
            parameter.value = parameter.min + (parameter.max - parameter.min) * value / 127.0

    def _bank_tracks(self):
        return tuple(strip.assigned_track() for strip in self._RemoteSL__mixer_controller._MixerController__strips)

    def _device_parameters(self):
        effect = self._RemoteSL__effect_controller
        return tuple(strip.assigned_parameter() for strip in effect._EffectController__strips)

    def _select_banked_track(self, index):
        track = self._bank_tracks()[index]
        if liveobj_valid(track):
            view = self.song().view
            if view.selected_track == track and track.is_foldable:
                track.fold_state = not track.fold_state
            else:
                view.selected_track = track

    def _create_clip(self):
        song = self.song()
        view = song.view
        slot = valid_session_midi_slot(song)
        if not liveobj_valid(slot) or slot.has_clip:
            self._message("Select an empty slot on an unfrozen MIDI track")
            return
        bars = CLIP_LENGTH_BARS[self._clip_length_index]
        slot.create_clip(clip_length_beats(song, bars))
        view.detail_clip = slot.clip
        slot.fire()
        if not song.is_playing:
            song.start_playing()
        song.session_record = True
        self._message("New MIDI clip: %d bar(s)" % bars)

    def _edit_selection(self, duplicate):
        song = self.song()
        view = song.view
        app_view = self.application().view
        track = view.selected_track
        clip = view.detail_clip
        selected = view.highlighted_clip_slot
        if ((app_view.is_view_visible("Detail/Clip") and native_step(clip))
                or (liveobj_valid(selected) and selected.has_clip and native_step(selected.clip))):
            self._message("Native SQ: duplicate or delete in Live")
            return
        if app_view.is_view_visible("Detail/Clip") and liveobj_valid(clip) and clip.is_midi_clip:
            note_ids = [note.note_id for note in clip.get_selected_notes_extended()]
            if note_ids:
                if duplicate:
                    copies = tuple(clip.duplicate_notes_by_id(note_ids))
                    if copies:
                        clip.select_notes_by_id(copies)
                else:
                    clip.remove_notes_by_id(note_ids)
                self._message(("Duplicated" if duplicate else "Deleted") + " MIDI notes")
                return

        slot = view.highlighted_clip_slot
        if (app_view.is_view_visible("Session") and liveobj_valid(slot)
                and slot.canonical_parent == track and slot.has_clip):
            if duplicate:
                destination = track.duplicate_clip_slot(tuple(track.clip_slots).index(slot))
                view.highlighted_clip_slot = track.clip_slots[destination]
                view.detail_clip = view.highlighted_clip_slot.clip
                self._message("Duplicated Session clip")
            else:
                slot.delete_clip()
                self._message("Deleted Session clip")
            return

        self._message("Select MIDI notes or a Session clip")

    def _transport(self, action, pressed):
        if action < 2:
            if not pressed:
                self._held.pop(action, None)
            elif action not in self._held:
                self._step_transport(action)
                self._held[action] = time.monotonic() + 0.28
            return

        if not pressed:
            return
        song = self.song()
        if action in (2, 3):
            now = time.monotonic()
            twice = now - self._last_transport_press.get(action, float("-inf")) <= 0.4
            if twice:
                self._last_transport_press.pop(action, None)
                song.stop_playing()
                song.current_song_time = 0.0
                if action == 3:
                    song.continue_playing()
            else:
                self._last_transport_press[action] = now
                if action == 2 or song.is_playing:
                    song.stop_playing()
                else:
                    song.start_playing()
        elif action == 4:
            song.loop = not song.loop
        else:
            song.session_record = not song.session_record

    def _step_transport(self, action):
        self.song().jump_by(-1.0 if action == 0 else 1.0)

    def _repeat_transport(self, now):
        for action, deadline in tuple(self._held.items()):
            if now >= deadline:
                self._step_transport(action)
                self._held[action] = now + 0.12

    def _left_lines(self):
        song = self.song()
        track = song.view.selected_track
        if self._picker is not None:
            picker = self._picker
            heading = "Folder: " + picker.group_name if picker.choosing_group else picker.name
            return heading, cells(("Prev", "Next", "Folder", "Preset", "Cancel", "", "", "Load"))
        if self._native_browser_device is not None:
            return "Hot-Swap: " + self._native_browser_device.name, "Use Enter in Live to load a preset"
        if self._device_mode and self._left_row != MIXER_POTS:
            return self._mapping_lines()
        if self._play:
            if self._left_row == ACTIONS:
                scenes = self._launcher.visible_scenes()
                numbers = range(self._launcher.scene_bank + 1, self._launcher.scene_bank + len(scenes) + 1)
                return cells("Scn %d" % number for number in numbers), cells(scene.name for scene in scenes)
            if self._left_row == TRACK_BUTTONS:
                seq = self._sequencer
                if seq.native_slot() is not None:
                    return "Native Step Sequencer", cells(("", "", "", "", "", "", "Fire", "Stop"))
                return cells(SEQUENCE_LABELS), cells(("", seq.pitch_name, "", seq.resolution_name,
                                                     "", seq.page + 1, "", ""))
        if self._menu == "length":
            bars = CLIP_LENGTH_BARS[self._clip_length_index]
            return "New Clip Length: %d bar(s)" % bars, "P1 Up/Down: Length   New: Create   Row Select: Back"
        if self._menu == "views":
            view = self.application().view
            values = [on_off(view.is_view_visible(name)) for name in VIEWS] + ["", ""]
            return cells(VIEW_LABELS), cells(values)
        if self._left_row == ACTIONS:
            values = (on_off(song.can_undo), on_off(song.can_redo), "", "",
                      "%d bar" % CLIP_LENGTH_BARS[self._clip_length_index], "",
                      on_off(song.metronome), "%.1f" % song.tempo)
            return cells(COMMANDS), cells(values)
        if self._left_row == TRACK_BUTTONS:
            has_mix = track != song.master_track
            switch = self._device_switch(self._selected_device())
            values = (on_off(track.mute) if has_mix else "", on_off(track.solo) if has_mix else "",
                      on_off(track.arm) if track.can_be_armed else "", on_off(song.session_automation_record),
                      "", on_off(switch.value > switch.min) if liveobj_valid(switch) else "", "", "")
            return cells(TRACK_COMMANDS), cells(values)
        if self._left_row == MIXER_POTS:
            values = [parameter_text(parameter) for parameter in self._track_parameters()]
            if track != song.master_track:
                values[2] = ("A", "None", "B")[int(track.mixer_device.crossfade_assign)]
            return cells(MIXER_LABELS), cells(values)
        if self._left_row == PADS:
            return cells("Pad %d" % n for n in range(1, 9)), cells(range(36, 44))

        parameters = self._device_parameters()
        if not any(liveobj_valid(parameter) for parameter in parameters):
            device = self._RemoteSL__effect_controller._EffectController__assigned_device
            if liveobj_valid(device):
                return ascii_text(device.name) or "Device Parameters", "No parameters mapped on this page"
            return "Device Parameters", "Select a device in Live"
        names = (parameter.name if liveobj_valid(parameter) else "" for parameter in parameters)
        return cells(names), cells(map(parameter_text, parameters))

    def _mapping_lines(self):
        parameters = self._mapping.parameters
        if self._left_row == ACTIONS:
            return cells("Learn %d" % i for i in range(1, WIDTH + 1)), cells(
                parameter.name if liveobj_valid(parameter) else "" for parameter in parameters
            )
        if self._left_row == TRACK_BUTTONS:
            device = self._selected_device()
            name = device.name if liveobj_valid(device) else "Select a device"
            return self._mapping.title + " | " + name, cells(DEVICE_LABELS)
        if self._mapping.mode == 2 and not any(liveobj_valid(p) for p in parameters):
            return "Favorites", "Select a parameter in Live, then press A1-A8"
        if not any(liveobj_valid(parameter) for parameter in parameters):
            return "Device Mapping", "Select a device with exposed parameters"
        names = (parameter.name if liveobj_valid(parameter) else "" for parameter in parameters)
        values = list(map(parameter_text, parameters))
        if self._mapping.last_page:
            # Prefix the page to the first parameter without replacing its value.
            names = list(names)
            names[0] = "%d:%s" % (self._mapping.page + 1, names[0])
        return cells(names), cells(values)

    def _track_names(self, tracks):
        visible = tuple(self.song().visible_tracks)
        names = []
        for track in tracks:
            if liveobj_valid(track):
                visible_name = ascii_text(track.name).strip()
                if not visible_name and track in visible:
                    visible_name = "Track %d" % (visible.index(track) + 1)
                names.append(visible_name)
            else:
                names.append("")
        return cells(names)

    def _right_lines(self):
        song = self.song()
        if self._right_row == LAUNCHER:
            scene_index = self._launcher.scene_offset + self._clip_row
            if scene_index >= len(song.scenes):
                return "Control  |  Clip Launcher", "No scene in this row"
            scene = song.scenes[scene_index]
            slots = self._launcher.row(self._bank_tracks(), self._clip_row)
            first = self._launcher.scene_offset + 1
            last = min(first + 1, len(song.scenes))
            return ("Control | Scene %d  %s  [%d-%d]" % (scene_index + 1, scene.name, first, last),
                    cells(map(clip_status, slots)))
        if self._right_row == STEPS:
            name, pages, enabled, filled, playhead = self._sequence_state
            seq = self._sequencer
            title = "Play + Transport" if self._play_transport else "Play"
            if seq.native_slot() is not None:
                labels = TRANSPORT_LABELS if self._step_row and self._play_transport else ("View", "Fire", "Stop")
                return "Live 13 | %s | Edit steps in Live" % name, cells(labels)
            heading = "%s | %s | %s | Pg %d/%d | Vel %d | %s" % (
                title, seq.pitch_name, seq.resolution_name, seq.page + 1, pages, seq.velocity, name
            )
            steps = []
            for index in range(self._step_row * WIDTH, (self._step_row + 1) * WIDTH):
                if self._play_transport and WIDTH <= index < WIDTH + len(TRANSPORT_LABELS):
                    steps.append(TRANSPORT_LABELS[index - WIDTH])
                    continue
                number = seq.page * STEP_COUNT + index + 1
                marker = ("*" if filled[index] else ".") if enabled[index] else "-"
                steps.append("%s%d%s" % (">" if index == playhead else "", number, marker))
            return heading, cells(steps)
        if self._right_row == MIX_TRACKS:
            tracks = self._bank_tracks()
            action = self._track_action()
            states = (self._track_state(track, action) for track in tracks)
            return self._track_names(tracks), cells(
                "%s %s" % (action.title(), on_off(state)) if state is not None else ""
                for state in states
            )
        if self._right_row == TRANSPORT:
            values = ("", "", on_off(not song.is_playing), on_off(song.is_playing), on_off(song.loop),
                      on_off(song.session_record), "", "")
            return cells(TRANSPORT_LABELS + ("Mute", "Solo")), cells(values)
        tracks = self._bank_tracks()
        values = (parameter_text(track.mixer_device.volume) if liveobj_valid(track) else "" for track in tracks)
        return self._track_names(tracks), cells(values)

    def _update_lcd(self, now):
        # Mirror the active page into both addresses because the MkII has one LCD.
        side = self._visible_side
        if self._speed_display is not None and now < self._speed_display[0]:
            _, name, bottom = self._speed_display
            top = "Speed Dial  |  " + name
        else:
            top, bottom = self._left_lines() if side == "left" else self._right_lines()
            status = self._messages.get(side)
            if status is not None:
                if now < status[0]:
                    bottom = status[1]
                else:
                    self._messages.pop(side)
        self._lcd.render("left", top, bottom)
        self._lcd.render("right", top, bottom)

    def _can_page_left(self):
        if self._picker is not None:
            picker = self._picker
            index, count = ((picker.group_index, len(picker.groups)) if picker.choosing_group
                            else (picker.item_index, len(picker.items)))
            return index + 1 < count, index > 0
        if self._device_mode:
            return self._mapping.page < self._mapping.last_page, self._mapping.page > 0
        if self._play and self._left_row != ENCODERS:
            return self._launcher.scene_bank + WIDTH < len(self.song().scenes), self._launcher.scene_bank > 0
        if self._left_row == ACTIONS:
            return self._clip_length_index + 1 < len(CLIP_LENGTH_BARS), self._clip_length_index > 0
        if self._left_row == TRACK_BUTTONS:
            return self._menu != "views", self._menu != "views"
        effect = self._RemoteSL__effect_controller
        device = effect._EffectController__assigned_device
        if liveobj_valid(device):
            bank = effect._EffectController__bank
            return bank + 1 < number_of_parameter_banks(device), bank > 0
        return False, False

    def _update_leds(self, now):
        song = self.song()
        track = song.view.selected_track
        track_is_mixable = liveobj_valid(track) and track != song.master_track
        device_switch = self._device_switch(self._selected_device())
        page_directions = self._step_page_directions() if self._play else None
        values = dict.fromkeys((*BUTTONS_A, *BUTTONS_B, *BUTTONS_C, *BUTTONS_D), False)
        browsing = self._picker is not None or self._native_browser_device is not None
        device_on = liveobj_valid(device_switch) and device_switch.value > device_switch.min
        if self._device_mode:
            values.update(zip(BUTTONS_A, (self._mapping.learned(i) for i in range(WIDTH))))
            values.update({32: liveobj_valid(self._mapping.locked), 33: bool(self._mapping.mode), 34: self._mapping.fine, 36: browsing, 37: device_on})
        elif self._play:
            values.update(zip(BUTTONS_A, (True for _ in self._launcher.visible_scenes())))
            seq = self._sequencer
            prev_page, next_page = page_directions
            if seq.native_slot() is not None:
                values.update({cc: False for cc in BUTTONS_B})
            else:
                values.update({32: seq.pitch > 0, 33: seq.pitch < 127, 36: prev_page, 37: next_page})
        else:
            values.update({
                24: song.can_undo, 25: song.can_redo, 30: song.metronome,
                32: track_is_mixable and track.mute,
                33: track_is_mixable and track.solo,
                34: track_is_mixable and track.can_be_armed and track.arm,
                35: song.session_automation_record, 36: browsing, 37: device_on,
            })
        if self._picker is not None:
            for cc in BUTTONS_B:
                values[cc] = cc in (32, 33, 34, 35, 36, 39)
        tracks = self._bank_tracks()
        if self._play:
            _, _, _, filled, playhead = self._sequence_state
            values.update({cc: filled[index] or index == playhead
                           for index, cc in enumerate((*BUTTONS_C, *BUTTONS_D))})
            native = self._sequencer.native_slot()
            if native is not None:
                values[40] = self.song().view.detail_clip == native.clip
                values[41] = native.clip.is_playing
        elif not self._transport_locked:
            blink = int(now * 4) % 2 == 0
            for index, row in enumerate((BUTTONS_C, BUTTONS_D)):
                values.update(zip(row, (self._clip_led(slot, blink) for slot in self._launcher.row(tracks, index))))
        else:
            action = self._track_action()
            values.update(zip(BUTTONS_C, (self._track_state(track, action) for track in tracks)))
            values.update({MUTE_MODIFIER: MUTE_MODIFIER in self._track_modifiers,
                           SOLO_MODIFIER: SOLO_MODIFIER in self._track_modifiers})
        if self._play_transport or (self._transport_locked and not self._play):
            values.update({50: not song.is_playing, 51: song.is_playing, 52: song.loop, 53: song.session_record})
        # CC 76 targets the same LED as D6 on this firmware.
        values[76] = values[53]
        values.update((row, row == self._left_row) for row in range(ACTIONS, FADERS))
        if self._device_mode:
            values[ENCODERS] = True
        values[FADERS] = self._right_row == FADERS
        if self._play:
            values[RIGHT_UP], values[RIGHT_DOWN] = page_directions
        elif not self._transport_locked:
            values[RIGHT_UP] = self._launcher.scene_offset > 0
            values[RIGHT_DOWN] = self._launcher.scene_offset + 2 < len(song.scenes)
        else:
            values[RIGHT_UP], values[RIGHT_DOWN] = self._right_row == MIX_TRACKS, self._right_row == TRANSPORT
        values[P1_UP], values[P1_DOWN] = self._can_page_left()
        count = len(song.visible_tracks) + len(song.return_tracks) + 1
        offset = self._RemoteSL__mixer_controller._MixerController__strip_offset
        values[P2_UP], values[P2_DOWN] = offset + WIDTH < count, offset > 0

        for cc, state in values.items():
            self._send_led(cc, int(bool(state)))

    @staticmethod
    def _clip_led(slot, blink):
        if not liveobj_valid(slot):
            return False
        if slot.is_triggered or slot.is_recording:
            return blink
        return slot.has_clip or slot.is_playing or slot.controls_other_clips

    def _send_led(self, cc, value):
        if self._leds.get(cc) != value:
            super().send_midi((CC_STATUS + SL_MIDI_CHANNEL, cc, value))
            self._leds[cc] = value

