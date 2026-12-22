"""6.1 launch test 10-25: the ✨ AI Style kit writer (claude-opus-5-5) on the API lane was ended as "stalled: the reply
sent nothing new for 330 s", then Claude Code timed out at 900 s, then again — 39.8 min and no learned style. Opus 5.5
cannot turn thinking off ("disabled" is a 400) and its thinking is "omitted" by default: a streamed reply sends a
thinking block and then nothing while it thinks. make_video now asks each model for its own "thinking off":
disabled; between_tools on Claude Sonnet 5.5; adaptive with display "summarized" on a model that always thinks (its
summary deltas keep the watchdog satisfied, billed the same).

    /usr/bin/python3 -m unittest tests.test_thinking_1025 -v
"""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import make_video as mv  # noqa: E402


class _Resp:
    def __init__(self, events):
        self.events = events
        self.encoding = None

    def iter_lines(self, decode_unicode=True):
        for delay, ev in self.events:
            time.sleep(delay)
            yield ev if isinstance(ev, str) else "data: " + json.dumps(ev)


def _block(i, kind):
    return {"type": "content_block_start", "index": i, "content_block": {"type": kind}}


class ThinkingOff(unittest.TestCase):
    def test_each_model_gets_its_own_off(self):
        self.assertEqual(mv._thinking_off({"model": "claude-sonnet-5"})["thinking"], {"type": "disabled"})
        self.assertEqual(mv._thinking_off({"model": "claude-haiku-5-5"})["thinking"], {"type": "disabled"})
        self.assertEqual(mv._thinking_off({"model": "claude-sonnet-5-5"})["thinking"], {"type": "between_tools"})
        for m in ("claude-opus-5-6", "claude-sonnet-5-6", "claude-opus-5-5", "claude-fable-5-1", "claude-fable-5"):
            self.assertEqual(mv._thinking_off({"model": m})["thinking"], {"type": "adaptive", "display": "summarized"})
            self.assertEqual(mv._thinking_off({"model": m}, stream=False)["thinking"], {"type": "adaptive"})

    def test_an_effort_level_keeps_the_streamed_summary(self):
        p = mv._thinking_off({"model": "claude-opus-5-5", "max_tokens": 1000})
        with mv.claude_effort("high"):
            mv._effort_payload(p, "anthropic")
        self.assertEqual(p["thinking"], {"type": "adaptive", "display": "summarized"})
        self.assertEqual(p["output_config"]["effort"], "high")

    def test_a_400_steps_back_once_at_a_time(self):
        p = mv._thinking_off({"model": "claude-opus-5-5"})
        self.assertTrue(mv._thinking_again(p))
        self.assertEqual(p["thinking"], {"type": "adaptive"})                  # a relay without "display"
        self.assertTrue(mv._thinking_again(p))
        self.assertNotIn("thinking", p)                                       # the model's own default
        self.assertFalse(mv._thinking_again(p))


class Watchdog(unittest.TestCase):
    def test_streamed_thinking_summaries_are_not_a_stall(self):
        ev = [(0, {"type": "message_start", "message": {"model": "claude-opus-5-5", "usage": {}}}),
              (0, _block(0, "thinking"))]
        ev += [(0.15, {"type": "content_block_delta", "index": 0,
                       "delta": {"type": "thinking_delta", "thinking": "weighing the kit…"}}) for _ in range(8)]
        ev += [(0, {"type": "content_block_stop", "index": 0}), (0, _block(1, "text")),
               (0, {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "KIT"}}),
               (0, {"type": "message_stop"})]
        self.assertEqual(mv._read_sse_text(_Resp(ev), info={}, stall_s=0.5), "KIT")

    def test_omitted_thinking_looked_like_a_stall(self):
        ev = [(0, {"type": "message_start", "message": {"model": "claude-opus-5-5", "usage": {}}}),
              (0, _block(0, "thinking"))]
        ev += [(0.2, "event: ping") for _ in range(5)]                        # pings never count as moving
        ev += [(0, _block(1, "text"))]
        with self.assertRaises(mv._ClaudeError):
            mv._read_sse_text(_Resp(ev), info={}, stall_s=0.5)


if __name__ == "__main__":
    unittest.main()
