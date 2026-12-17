from ableton.v2.base import liveobj_valid

from .session import WIDTH


def dial_delta(value):
    ticks = value & 0x3F
    return -ticks if value & 0x40 else ticks


def move_parameter(parameter, delta, fine=False):
    if not liveobj_valid(parameter) or not parameter.is_enabled or not delta:
        return
    minimum, maximum = parameter.min, parameter.max
    step = 1.0 if parameter.is_quantized else (maximum - minimum) / (1270.0 if fine else 127.0)
    parameter.value = max(minimum, min(maximum, parameter.value + delta * step))


import json
import os
import re
import hashlib

GROUPS = (
    ("Filter", "cutoff|reson|filter|vcf"),
    ("LFO", "lfo|vibrato"),
    ("Env", "attack|decay|sustain|release|env|adsr"),
    ("Osc", "osc|wave|unison|detune|pitch"),
    ("FX", "delay|reverb|echo|chorus|drive|distort|phaser"),
    ("Output", "gain|level|volume|pan|output|mix"),
)


def label(p):
    return getattr(p, "original_name", "") or getattr(p, "name", str(p))


class DeviceMapping:
    def __init__(self, folder=None):
        self.folder = folder or os.path.expanduser("~/Library/Application Support/RemoteSL MkII/Profiles")
        self._device = None
        self._parameters = ()
        self._pages = {}
        self._banks = [("Live", ())]
        self.page = self.mode = 0
        self.locked = None
        self.fine = False
        self.profile = {}
        self.error = ""
        self.path = None

    def refresh(self, device):
        params = tuple(device.parameters)[1:] if liveobj_valid(device) else ()
        if device == self._device and params == self._parameters:
            return
        if liveobj_valid(self._device):
            self._pages[self._device, self.mode] = self.page
        self._pages = {k:v for k,v in self._pages.items() if liveobj_valid(k[0])}
        self._device, self._parameters = device, params
        self.profile, self.error, self.path = {}, "", None
        self.mode = 0
        if params:
            identity = [getattr(device, "class_name", ""), getattr(device, "class_display_name", ""),
                        [label(p) for p in params]]
            key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
            self.path = os.path.join(self.folder, key + ".json")
            try:
                with open(self.path, encoding="utf8") as f:
                    data = json.load(f)
                if (not isinstance(data, dict) or data.get("identity") != identity
                        or data.get("mode") not in (0,1,2)
                        or not isinstance(data.get("slots"), dict)
                        or not all(type(i) is int and 0 <= i < len(params) for i in data["slots"].values())):
                    raise ValueError()
                self.profile = data
                self.mode = int(data["mode"])
            except FileNotFoundError:
                self.profile = dict(identity=identity, mode=0, slots={})
            except (OSError, ValueError):
                self.error = "Profile unreadable - session only"
                self.profile = dict(identity=identity, mode=0, slots={})
        self._build()

    def _save(self):
        if not self.path or self.error:
            return
        try:
            os.makedirs(self.folder, exist_ok=True)
            temp = self.path + ".%d.tmp" % os.getpid()
            with open(temp, "w", encoding="utf8") as f:
                json.dump(self.profile, f, ensure_ascii=False, indent=2)
            os.replace(temp, self.path)
        except OSError:
            self.error = "Save failed - session only"

    def _build(self):
        groups = {"Live": list(range(len(self._parameters)))}
        if self.mode == 1:
            groups = {}
            for i,p in enumerate(self._parameters):
                group = next((g for g,r in GROUPS if re.search(r,label(p),re.I)), "Other")
                groups.setdefault(group, []).append(i)
        self._banks = [(g,ids[i:i+WIDTH]) for g,ids in groups.items() for i in range(0,len(ids),WIDTH)]
        if self.mode == 2:
            self._banks = [("Favorites", ())]
        if not self._banks:
            self._banks = [("Live", ())]
        self.page = min(self.last_page, self._pages.get((self._device,self.mode),0))

    def cycle(self):
        if self._parameters:
            self._pages[self._device,self.mode] = self.page
            self.mode = (self.mode + 1) % 3
            self.profile["mode"] = self.mode
            self._build()
            self._save()

    @property
    def title(self):
        return "%s %d/%d" % (self._banks[self.page][0],self.page+1,len(self._banks))

    @property
    def last_page(self):
        return len(self._banks)-1

    def key(self,index):
        return "%d/%d/%d" % (self.mode,self.page,index)

    @property
    def parameters(self):
        ids = self._banks[self.page][1]
        slots = self.profile.get("slots",{})
        result = []
        for i in range(WIDTH):
            j = slots.get(self.key(i),ids[i] if i < len(ids) else None)
            result.append(None if j is None else self._parameters[j])
        return tuple(result)

    def move_page(self,delta):
        self.page = max(0,min(self.last_page,self.page+delta))

    def learn(self,index,parameter):
        if liveobj_valid(parameter) and parameter in self._parameters:
            self.profile["slots"][self.key(index)] = self._parameters.index(parameter)
            self._save()
            return True
        return False

    def reset(self,index):
        self.profile.get("slots",{}).pop(self.key(index),None)
        self._save()

    def learned(self,index):
        return self.key(index) in self.profile.get("slots",{})
