#include <CoreFoundation/CoreFoundation.h>
#include <CoreMIDI/CoreMIDI.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/usb/IOUSBLib.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

// Pipe events are one byte. MIDI pitches use bit 7; Speed Dial values are 7-bit.
static void send_event(uint8_t event) {
    (void)write(STDOUT_FILENO, &event, 1);
}

typedef struct {
    int enabled;
    MIDIClientRef client;
    MIDIPortRef port;
    MIDIEndpointRef source;
    uint64_t next_scan;
} KeyboardInput;

static int midi_property_equals(MIDIObjectRef object, CFStringRef name, CFStringRef expected) {
    CFStringRef value = NULL;
    if (MIDIObjectGetStringProperty(object, name, &value) != noErr || !value) return 0;
    int matches = CFStringCompare(value, expected, kCFCompareCaseInsensitive) == kCFCompareEqualTo;
    CFRelease(value);
    return matches;
}

static int midi_is_online(MIDIObjectRef object) {
    SInt32 offline = 1;
    return MIDIObjectGetIntegerProperty(object, kMIDIPropertyOffline, &offline) == noErr && !offline;
}

static MIDIEndpointRef find_keyboard_source(void) {
    const ItemCount count = MIDIGetNumberOfDevices();
    for (ItemCount i = 0; i < count; ++i) {
        MIDIDeviceRef device = MIDIGetDevice(i);
        if (midi_property_equals(device, kMIDIPropertyModel, CFSTR("SL MkII")) &&
            midi_property_equals(device, kMIDIPropertyManufacturer, CFSTR("Novation")) &&
            midi_is_online(device)) {
            // On the Ableton template the first entity is USB Port 1 (keyboard).
            MIDIEntityRef entity = MIDIDeviceGetEntity(device, 0);
            if (entity) {
                MIDIEndpointRef source = MIDIEntityGetSource(entity, 0);
                if (source) return source;
            }
        }
    }
    return 0;
}

static void remember_note_on(void *context, MIDITimeStamp time_stamp, MIDIUniversalMessage event) {
    (void)time_stamp;
    if (event.type == kMIDIMessageTypeChannelVoice1 &&
        event.channelVoice1.status == kMIDICVStatusNoteOn && event.channelVoice1.note.velocity) {
        *(int *)context = event.channelVoice1.note.number;
    }
}

static void start_keyboard_input(KeyboardInput *keyboard) {
    MIDIClientRef client;
    if (MIDIClientCreateWithBlock(CFSTR("SL MkII Keybed"), &client, NULL) != noErr) return;
    OSStatus status = MIDIInputPortCreateWithProtocol(
        client, CFSTR("Keybed (Port 1)"), kMIDIProtocol_1_0, &keyboard->port,
        ^(const MIDIEventList *events, void *source_context) {
            (void)source_context;
            int last_pitch = -1;
            MIDIEventListForEachEvent(events, remember_note_on, &last_pitch);
            if (last_pitch >= 0) send_event((uint8_t)(0x80 | last_pitch));
        });
    if (status == noErr)
        keyboard->client = client;
    else {
        MIDIClientDispose(client);
        keyboard->port = 0;
    }
}

static void refresh_keyboard_input(KeyboardInput *keyboard) {
    if (!keyboard->enabled) return;
    uint64_t now = clock_gettime_nsec_np(CLOCK_MONOTONIC);
    if (now < keyboard->next_scan) return;
    keyboard->next_scan = now + 1000000000;
    if (!keyboard->client) start_keyboard_input(keyboard);
    if (!keyboard->port) return;
    if (keyboard->source && midi_is_online(keyboard->source)) return;
    if (keyboard->source) {
        MIDIPortDisconnectSource(keyboard->port, keyboard->source);
        keyboard->source = 0;
    }
    MIDIEndpointRef source = find_keyboard_source();
    if (source && MIDIPortConnectSource(keyboard->port, source, NULL) == noErr)
        keyboard->source = source;
}

static int property_equals(io_service_t service, CFStringRef name, int expected) {
    CFTypeRef property = IORegistryEntryCreateCFProperty(service, name, kCFAllocatorDefault, 0);
    if (!property) return 0;
    int value = -1;
    if (CFGetTypeID(property) == CFNumberGetTypeID())
        CFNumberGetValue(property, kCFNumberIntType, &value);
    CFRelease(property);
    return value == expected;
}

static IOUSBInterfaceInterface300 **open_speed_dial_interface(void) {
    io_iterator_t iter;
    if (IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching("IOUSBHostInterface"),
                                     &iter) != kIOReturnSuccess) return NULL;

    IOUSBInterfaceInterface300 **interface = NULL;
    io_service_t service;
    while (!interface && (service = IOIteratorNext(iter))) {
        if (property_equals(service, CFSTR("idVendor"), 0x1235) &&
            property_equals(service, CFSTR("idProduct"), 0x000b) &&
            property_equals(service, CFSTR("bInterfaceNumber"), 2) &&
            property_equals(service, CFSTR("bInterfaceClass"), 0xff)) {
            IOCFPlugInInterface **plugin;
            SInt32 score;
            if (IOCreatePlugInInterfaceForService(service, kIOUSBInterfaceUserClientTypeID,
                          kIOCFPlugInInterfaceID, &plugin, &score) == kIOReturnSuccess) {
                (void)(*plugin)->QueryInterface(plugin,
                    CFUUIDGetUUIDBytes(kIOUSBInterfaceInterfaceID300), (LPVOID *)&interface);
                IODestroyPlugInInterface(plugin);
            }
        }
        IOObjectRelease(service);
    }
    IOObjectRelease(iter);
    if (interface && (*interface)->USBInterfaceOpen(interface) != kIOReturnSuccess) {
        (*interface)->Release(interface);
        interface = NULL;
    }
    return interface;
}

static void read_speed_dial(IOUSBInterfaceInterface300 **interface, KeyboardInput *keyboard) {
    UInt8 count;
    if ((*interface)->GetNumEndpoints(interface, &count) != kIOReturnSuccess) return;
    UInt8 read_pipe = 0;
    for (UInt8 i = 1; i <= count; i++) {
        UInt8 direction, number, type, interval;
        UInt16 max_packet_size;
        if ((*interface)->GetPipeProperties(interface, i, &direction, &number, &type,
                                                &max_packet_size, &interval) == kIOReturnSuccess &&
            direction == kUSBIn && number == 6 && type == kUSBBulk) {
            read_pipe = i;
            break;
        }
    }
    if (!read_pipe) return;

    while (getppid() != 1) {
        refresh_keyboard_input(keyboard);
        uint8_t events[64];
        UInt32 length = sizeof(events);
        IOReturn result = (*interface)->ReadPipeTO(interface, read_pipe, events, &length, 250, 500);
        if (result == kIOReturnTimeout || result == kIOUSBTransactionTimeout) continue;
        if (result != kIOReturnSuccess) break;
        for (UInt32 i = 0; i + 3 < length; i += 4) {
            const uint8_t *event = &events[i];
            // Novation's Automap interface uses USB MIDI event packets on cable 2.
            if (event[0] == 0x2b && event[1] == 0xbf && event[2] == 0x66 && event[3] < 0x80) {
                send_event(event[3]);
            }
        }
    }
}

int main(int argc, char **argv) {
    signal(SIGPIPE, SIG_DFL);
    // CoreMIDI calls the receive block on a high-priority thread.
    int flags = fcntl(STDOUT_FILENO, F_GETFL);
    if (flags < 0 || fcntl(STDOUT_FILENO, F_SETFL, flags | O_NONBLOCK) < 0) return 1;
    // An earlier script may still start this helper without arguments after an update.
    KeyboardInput keyboard = {.enabled = argc == 2 && strcmp(argv[1], "--keybed") == 0};
    while (getppid() != 1) {
        refresh_keyboard_input(&keyboard);
        IOUSBInterfaceInterface300 **interface = open_speed_dial_interface();
        if (interface) {
            read_speed_dial(interface, &keyboard);
            (*interface)->USBInterfaceClose(interface);
            (*interface)->Release(interface);
        }
        sleep(1);
    }
    if (keyboard.client) MIDIClientDispose(keyboard.client);
    return 0;
}
