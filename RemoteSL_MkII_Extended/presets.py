from itertools import islice

import Live
from ableton.v2.base import liveobj_valid


DEVICE_CATEGORIES = {
    Live.Device.DeviceType.instrument: "instruments",
    Live.Device.DeviceType.audio_effect: "audio_effects",
    Live.Device.DeviceType.midi_effect: "midi_effects",
}


def _find_device_folder(root, names, depth):
    children = tuple(islice(root.children, 192))
    for item in children:
        if item.name.casefold() in names and (item.is_folder or item.is_device):
            return item
    if depth:
        for item in children:
            if item.is_folder and not item.is_loadable:
                match = _find_device_folder(item, names, depth - 1)
                if match is not None:
                    return match
    return None


def _preset_groups(folder, depth=2, label="Factory"):
    direct = []
    groups = []
    for item in islice(folder.children, 256):
        if item.is_folder and depth:
            groups.extend(_preset_groups(item, depth - 1, item.name))
        elif item.is_loadable and not item.is_device:
            direct.append((item.name, item))
    if direct:
        groups.insert(0, (label, tuple(direct)))
    return groups


class PresetPicker:
    """Hold a browser selection until the user presses Load."""

    def __init__(self, browser, device):
        self.browser = browser
        self.device = device
        self.plugin = isinstance(device, Live.PluginDevice.PluginDevice)
        self.groups = self._groups()
        self.group_index = 0
        self.item_index = 0
        self.choosing_group = False
        if self.plugin and self.groups:
            self.item_index = max(0, min(device.selected_preset_index, len(self.items) - 1))

    def _groups(self):
        if self.plugin:
            names = tuple(self.device.presets)
            return [("Plug-in", tuple((name, index) for index, name in enumerate(names)))] if names else []
        category = DEVICE_CATEGORIES.get(self.device.type)
        if category is None:
            return []
        names = {self.device.class_display_name.casefold(), self.device.class_name.casefold()}
        folder = _find_device_folder(getattr(self.browser, category), names, depth=2)
        return _preset_groups(folder) if folder is not None else []

    @property
    def group_name(self):
        return self.groups[self.group_index][0]

    @property
    def items(self):
        return self.groups[self.group_index][1]

    @property
    def name(self):
        return self.items[self.item_index][0]

    def move(self, direction):
        if self.choosing_group:
            index = max(0, min(len(self.groups) - 1, self.group_index + direction))
            if index != self.group_index:
                self.group_index = index
                self.item_index = 0
        else:
            self.item_index = max(0, min(len(self.items) - 1, self.item_index + direction))

    def load(self):
        item = self.items[self.item_index][1]
        if self.plugin:
            self.device.selected_preset_index = item
            return

        previous_target = self.browser.hotswap_target
        self.browser.hotswap_target = self.device
        try:
            self.browser.load_item(item)
        finally:
            self.browser.hotswap_target = previous_target if liveobj_valid(previous_target) else None
