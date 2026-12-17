from _Framework.Capabilities import (
    CONTROLLER_ID_KEY,
    PORTS_KEY,
    NOTES_CC,
    REMOTE,
    SCRIPT,
    SYNC,
    controller_id,
    inport,
    outport,
)

from .surface import RemoteSLMkIIExtended


def create_instance(c_instance):
    return RemoteSLMkIIExtended(c_instance)


def get_capabilities():
    return {
        CONTROLLER_ID_KEY: controller_id(
            vendor_id=4661,
            product_ids=[11],
            model_name="SL MkII Extended",
        ),
        PORTS_KEY: [
            inport(props=[NOTES_CC, REMOTE]),
            inport(props=[NOTES_CC, REMOTE, SCRIPT]),
            outport(props=[NOTES_CC, SYNC]),
            outport(props=[SCRIPT]),
        ],
    }
