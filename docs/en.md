# ReMOTE 25 SL MkII User Guide

**RemoteSL MkII Extended · v3.4**　[简体中文](zh-CN.md)

## 01　Setup and first run

This Ableton Live control surface adds mixing, performance, sequencing and plug-in controls. The included Speed Dial helper runs on Apple Silicon Macs. Live 13.0b29 loaded the script and reported the hardware online. Some button combinations still await hands-on testing. The script relies on internal Live RemoteSL interfaces that can change between releases.

1. Quit Live. Move any previous installation outside Remote Scripts as a backup. Copy the entire `RemoteSL_MkII_Extended` folder into `~/Music/Ableton/User Library/Remote Scripts/`. If you moved your User Library, use its actual location. Check that `__init__.py` sits directly inside the script folder. All Live versions sharing the library will see this update.
2. Select the dedicated **Ableton Live template** on the keyboard. Keep GM template 9 for standalone use. Start Live. Under Link, Tempo & MIDI, select RemoteSL_MkII_Extended and assign **SL MkII Port 2** to both input and output. Assign only one control surface to these ports.
3. Enable Track for input ports 1 and 2. Keys use port 1, pads and control messages use port 2. To play keys and pads together, set MIDI From to All Ins and monitor or arm a track with an instrument.
4. In a blank test Set, select a device with several parameters. Double-tap the encoder Row Select and turn encoder 1. Check that the parameter, LCD and LED ring move together. Double-tap again to leave.

## 02　Panel guide

Number each row from 1 to 8, left to right. A and B are the upper and lower left button rows. C and D are the upper and lower rows under the faders. Press the Row Select beside a row to display it. Touching encoders, pots or faders also changes the display.

| Gesture | Result |
|---|---|
| Hold the pot and pad Row Select buttons together | Switch between Control and Play. Control is the startup layer |
| Double-tap encoder Row Select within 0.34 seconds | Toggle Device Mapping while keeping the right-hand layer |
| P1 | Page through parameters, menus or scenes according to the displayed row |
| P2 | Change banks of eight tracks. Faders control their volumes |
| Hold fader Row Select and press C1–8 | Select a track. Select the same group again to fold or unfold it |
| Transport | Toggle transport controls. Check the LCD as the hardware lamp may stay off |

Pots 1–8 control selected-track volume, pan, crossfade assignment A/None/B and sends 1–5. Missing sends have no effect. Pads play notes 36–43. Press Speed Dial for the hardware template menu. Turning it changes the parameter selected in Live, or tempo by 1 BPM per tick when no parameter is selected.

## 03　Control · Mixer and clips

| Number | A · upper left | B · lower left |
|---|---|---|
| 1 | Undo | Mute |
| 2 | Redo | Solo |
| 3 | Delete | Arm |
| 4 | Duplicate | Automation Arm |
| 5 | New MIDI clip | Browse presets |
| 6 | Plug-in window or Device View | Device on/off |
| 7 | Metronome | Previous device |
| 8 | Tap tempo | Next device |

**Check the selection first.** With selected MIDI notes in visible Clip View, A3/A4 act on those notes. Otherwise they can delete or duplicate the entire highlighted Session clip. Edit native SQ clips in Live.

**Record a new clip.** Display row A and use P1 to choose 1, 2, 4, 8 or 16 bars. The default is 4. Press row A Select to return. Select an empty Session slot on an unfrozen MIDI track and press A5. Live creates and launches the clip and enables Session Record.

**Views.** Display row B, then press its Row Select again or use P1. B1–6 access Session, Arrangement, Browser, Clip, Device Chain and Detail. B8 returns.

**Transport off.** C and D launch clips across eight tracks and two scenes. Their Row Select buttons move up or down one scene. P2 changes track banks. Queued or recording clips blink. Empty slots follow Live’s stop and record behavior.

**Transport on.** C1–8 toggle arm. Hold D7 or D8 and press C to toggle mute or solo respectively. D1–6 provide rewind, fast-forward, stop, play, loop and Session Record. Hold rewind or fast-forward to repeat. Double-tap stop or play within 0.4 seconds to return to 1.1.1.

## 04　Play · Sixteen-step editing

1. Select an empty Session slot or MIDI notes clip on an unfrozen MIDI track. Enter Play. Leave Device Mapping to use the A/B commands and pad pitch selection.
2. Play a key to choose the pitch. The pitch stays selected after release and keeps the previous velocity. Hit a pad to set both pitch and velocity. Defaults are note 36, velocity 100 and a 1/16 grid.
3. C1–8 address steps 1–8 and D1–8 address steps 9–16. Press again to remove notes of that pitch starting on the grid point. On an empty slot, the first step creates a MIDI notes clip long enough for the chosen bar count or one full page, whichever is longer. Step edits are disabled during recording.
4. Use the upper and lower right Row Select buttons for the previous and next page. Pages follow the loop or, with looping off, the start and end markers. On the LCD, `*` marks a note, `>` the playhead and `-` an unavailable step.

| Button | Play action |
|---|---|
| A1–8 | Launch scenes. Display row A and use P1 to change scene banks |
| B1 / B2 | Pitch down / up one semitone |
| B3 / B4 | Change grid across 1/32, 1/16, 1/8 and 1/4 |
| B5 / B6 | Previous / next page |
| B7 / B8 | Launch selected clip / stop global playback |

With Play Transport on, D1–6 become transport controls. C and D7–8 still edit steps. Toggle Transport off to restore all 16 steps. Returning to Control restores its previous transport state.

**Live 13 native Step Sequencer.** When the display shows SQ, C1 opens Clip View, C2 launches the slot and C3 stops that slot. B7 launches and B8 stops global playback. Edit native steps in Live. The script never converts the clip automatically. Choose a MIDI notes clip to edit all 16 steps from the keyboard.

## 05　Device Mapping · Plug-ins

Double-tap encoder Row Select to control eight parameters at a time. P1 changes pages. Live’s status bar shows the page title and number. The LCD shows names and values, and LED rings show relative positions. Returning to the same device instance restores the page for each layout during the current session.

| Button | Action |
|---|---|
| B1 Lock | Lock to the current device or resume following selection. B7/B8 are disabled while locked |
| B2 Layout | Cycle through Live order, automatic English keyword groups and eight Favorites slots |
| B3 Fine | Reduce the step size for continuous parameters to one tenth. Discrete parameters still move in whole steps |
| B4–8 | Window, browse, device on/off, previous device, next device |
| A1–8 | Learn a selected parameter from the target device. Assigned buttons light up |
| Encoder Row Select + A | Clear the assignment. Favorites slots return to empty |
| Hold B3 + A | Restore the default of a writable continuous parameter. Pressing B3 also toggles Fine. Check its LED |

**Build a Favorites page.** Use B2 to reach Favorites. Select Cutoff in Live and press A1. Select Resonance and press A2. Encoders 1 and 2 now control these parameters. Assignments in other layouts stay intact. Automatic grouping recognizes Filter, LFO, Env, Osc, FX, Output and Other. Groups appear in order of first occurrence and continue on another page after eight parameters.

**Browse presets.** Press B5 to browse. B1/B2 move backward and forward, B3/B4 select folder or preset navigation, B8 loads and B5–7 exit. In Live Hot-Swap, use B1/B2 to scroll and press Enter on the computer to load. B8 displays a reminder. Browse commands take priority while browsing.

**Persistence.** Learning, clearing a slot or changing layouts writes JSON to `~/Library/Application Support/RemoteSL MkII/Profiles/`. Device class, class display name and ordered original parameter names define a profile. Matching signatures share assignments across Sets. Reordering exposed parameters can select another profile. Different plug-ins with identical signatures can share a profile. Unreadable profiles are protected from automatic overwrites.

## 06　Troubleshooting and rollback

- **Keys play but controls do nothing.** Check the dedicated Ableton template, both Port 2 assignments and duplicate control surfaces. GM 9 does not enable this integration.
- **Missing parameters.** Expose the controls with Configure in Live. Check B1 lock, layout and page. LCD cells show up to eight printable ASCII characters. Non-Latin names may appear blank.
- **Speed Dial or key pitch selection fails.** Check execute permissions on the included arm64 helper. Build it from C using the repository instructions if needed. Pads and B1/B2 also select pitch.
- **Restore a previous version.** Quit Live, move the current script out and restore the backup. Keep Profiles for future use. This leaves hardware templates unchanged.
