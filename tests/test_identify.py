import io
import unittest
from pathlib import Path
from types import SimpleNamespace

from kamvas_bridge.actions import EV_KEY, EV_REL, REL_HWHEEL, REL_WHEEL
from kamvas_bridge.config import parse_config
from kamvas_bridge.identify import IdentifyError, format_event_line, run_identify
from kamvas_bridge.remapper import (
    BTN_0,
    BTN_1,
    BTN_5,
    REL_WHEEL_HI_RES,
    EventTranslator,
)


class IdentifyTests(unittest.TestCase):
    def test_formats_button_press_release_and_hold_events(self) -> None:
        config = parse_config('[buttons]\nBTN_1 = "hold:space"\n')
        translator = EventTranslator(config)
        path = Path("/dev/input/event12")

        press = format_event_line(path, EV_KEY, BTN_0, 1, translator)
        release = format_event_line(path, EV_KEY, BTN_0, 0, translator)
        hold_press = format_event_line(path, EV_KEY, BTN_1, 1, translator)
        hold_release = format_event_line(path, EV_KEY, BTN_1, 0, translator)
        center = format_event_line(path, EV_KEY, BTN_5, 1, translator)

        self.assertEqual(
            press,
            "/dev/input/event12  EV_KEY  BTN_0 (256)  value=1 (press)  -> ctrl+z",
        )
        self.assertEqual(
            release,
            "/dev/input/event12  EV_KEY  BTN_0 (256)  value=0 (release)  -> (no-op; configured: ctrl+z)",
        )
        self.assertEqual(
            hold_press,
            "/dev/input/event12  EV_KEY  BTN_1 (257)  value=1 (press)  -> hold:space [press]",
        )
        self.assertEqual(
            hold_release,
            "/dev/input/event12  EV_KEY  BTN_1 (257)  value=0 (release)  -> hold:space [release]",
        )
        self.assertEqual(
            center,
            "/dev/input/event12  EV_KEY  BTN_5 (261)  value=1 (press)  -> cycle_top_dial",
        )

    def test_formats_dial_events_and_filters_hi_res_by_default(self) -> None:
        translator = EventTranslator()
        path = Path("/dev/input/event12")

        top_cw = format_event_line(path, EV_REL, REL_WHEEL, 1, translator)
        bottom_ccw = format_event_line(path, EV_REL, REL_HWHEEL, -1, translator)
        hi_res_hidden = format_event_line(path, EV_REL, REL_WHEEL_HI_RES, 120, translator)
        hi_res_shown = format_event_line(
            path, EV_REL, REL_WHEEL_HI_RES, 120, translator, include_hi_res=True
        )

        self.assertEqual(
            top_cw,
            "/dev/input/event12  EV_REL  REL_WHEEL (8)  value=+1  -> scroll_up (top_dial clockwise)",
        )
        self.assertEqual(
            bottom_ccw,
            "/dev/input/event12  EV_REL  REL_HWHEEL (6)  value=-1  -> zoom_out (bottom_dial counterclockwise)",
        )
        self.assertIsNone(hi_res_hidden)
        self.assertEqual(
            hi_res_shown,
            "/dev/input/event12  EV_REL  REL_WHEEL_HI_RES (11)  value=+120  -> (ignored hi-res)",
        )

    def test_run_identify_prints_events_and_stops_at_count(self) -> None:
        class FakeDevice:
            def __init__(self, path: str) -> None:
                self.path = path
                self.closed = False

            async def async_read_loop(self):
                yield SimpleNamespace(type=0, code=0, value=0)  # EV_SYN ignored
                yield SimpleNamespace(type=EV_KEY, code=BTN_5, value=1)
                yield SimpleNamespace(type=EV_REL, code=REL_WHEEL, value=1)
                yield SimpleNamespace(type=EV_REL, code=REL_HWHEEL, value=-1)

            def close(self) -> None:
                self.closed = True

        output = io.StringIO()
        status = run_identify(
            device=Path("/dev/input/event7"),
            count=2,
            input_device_class=FakeDevice,
            stream=output,
        )

        self.assertEqual(status, 0)
        lines = output.getvalue().splitlines()
        event_lines = [line for line in lines if line.startswith("/dev/input/event7")]
        self.assertEqual(len(event_lines), 2)
        self.assertIn("BTN_5 (261)", event_lines[0])
        self.assertIn("REL_WHEEL (8)", event_lines[1])

    def test_run_identify_rejects_non_positive_count(self) -> None:
        with self.assertRaisesRegex(IdentifyError, "greater than zero"):
            run_identify(device=Path("/dev/input/event7"), count=0)


if __name__ == "__main__":
    unittest.main()
