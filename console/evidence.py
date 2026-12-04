from console.keys import Touch
from console.pedal import PedalCapture


def encode_capture_fact(capture: PedalCapture):
    return {'at': capture.down_at, 'captured': list(capture.touch_ids)}


def encode_release_fact(touch: Touch, ordinal, capture: PedalCapture | None):
    eligibility = {'mode': 'ordinary'}
    if capture is not None and touch.touch_id in capture.touch_ids:
        eligibility = {'mode': 'capture', 'down_id': capture.down_id}
    return {'touch_id': touch.touch_id, 'key': touch.key, 'at': ordinal,
            'eligibility': eligibility}


def encode_lift_fact(capture: PedalCapture, ordinal):
    return {'at': ordinal, 'down_id': capture.down_id}
