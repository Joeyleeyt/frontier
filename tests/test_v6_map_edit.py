"""A v6 map run drawn again by the self-review / the editor goes to the v6 engine, not maps.py (10-23 Concorde bench:
two self-review map repairs failed with "map page never got ready: Cannot read properties of undefined (reading 'lo')"
because timeline._cli_graphic_locked gave the v6 spec to maps.render).

    /usr/bin/python3 -m unittest tests.test_v6_map_edit -v
"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import timeline  # noqa: E402

V6 = {"duration": 8.0, "edit": "cut", "family": "M1", "fills": [{"reveal": "fade", "role": "subject", "t": 5.4,
                                                                    "target": "m1"}],
      "routes": [], "src": "eox16", "summary": False, "variant": "crushed",
      "stops": [{"km": 1813, "lat": 40.75, "lon": -73.98, "name": "New York", "t": 1.6},
                {"km": 1813, "lat": 51.45, "lon": -3.5, "name": "Bristol Channel", "t": 5.4}]}


class V6MapEditTest(unittest.TestCase):
    def test_v6_spec_goes_to_maprun_without_a_second_lock(self):
        calls = {}

        def prepare(rp):
            calls["prepared"] = json.loads(Path(rp).read_text(encoding="utf-8"))
            return Path(rp).with_suffix(".tl.json"), {"o": 1}, {}, {}

        def render(tlp, out=None, optics=None, lock=True):
            calls.update(out=out, lock=lock)
            Path(out).write_bytes(b"x")

        fake_maprun = types.SimpleNamespace(prepare=prepare, render=render)
        fake_maps = types.SimpleNamespace(render=lambda *a, **k: calls.update(v5=True))
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.dict(sys.modules, {"visual6.maprun": fake_maprun, "maps": fake_maps}), \
                mock.patch("visual6.maprun", fake_maprun, create=True):
            out = Path(td) / "ed_x_map.mp4"
            timeline._render_v6_map(dict(V6), out, td)
            self.assertEqual(calls["prepared"]["family"], "M1")
            self.assertFalse(calls["lock"])                 # this process already holds render_lock
            self.assertEqual(calls["out"], str(out))
            self.assertNotIn("v5", calls)

    def test_only_specs_with_family_and_stops_are_v6(self):
        src = (Path(timeline.__file__)).read_text(encoding="utf-8")
        self.assertIn('if sc.get("family") and isinstance(sc.get("stops"), list):', src)
        self.assertIn("maps.render([(sc, out)], workers=1)", src)   # a v5 map spec still goes to maps.py


if __name__ == "__main__":
    unittest.main()
