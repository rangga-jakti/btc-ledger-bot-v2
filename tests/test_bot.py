import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import main as bot_module


def candle(asset, step, close):
    return {
        "asset": asset,
        "t": 1_796_084_100_000 + step * 900_000,
        "open": str(close),
        "high": str(close),
        "low": str(close),
        "close": str(close),
        "volume": "0",
    }


class BotProtocolTest(unittest.TestCase):
    def test_holds_during_warmup(self):
        bot = bot_module.Bot()
        for step in range(10):
            for asset in bot_module.ASSETS:
                decision = bot.on_candle(candle(asset, step, 1_000_000))
                self.assertEqual(decision, {"action": "hold"})

    def test_unknown_asset_and_bad_lines_hold(self):
        bot = bot_module.Bot()
        self.assertEqual(bot.on_candle({"asset": "DOGE"}), {"action": "hold"})
        self.assertEqual(
            bot.on_candle({"asset": "ETH", "t": 1, "open": "x", "close": "y"}),
            {"action": "hold"},
        )

    def test_decisions_are_always_protocol_valid(self):
        bot = bot_module.Bot()
        price = {"ETH": 30_000_000_000, "SOL": 1_200_000_000, "RAY": 22_000_000}
        for step in range(288):
            for asset in bot_module.ASSETS:
                drift = 1.0 + 0.0015 * ((step % 40) - 12)
                price[asset] = int(price[asset] * drift)
                decision = bot.on_candle(candle(asset, step, price[asset]))
                self.assertIn(decision["action"], ("hold", "buy", "sell"))
                if decision["action"] == "hold":
                    self.assertEqual(set(decision), {"action"})
                else:
                    self.assertEqual(set(decision), {"action", "pct"})
                    self.assertIsInstance(decision["pct"], int)
                    self.assertGreaterEqual(decision["pct"], 20)
                    self.assertLessEqual(decision["pct"], 100)

    def test_stdin_stdout_round_trip(self):
        lines = []
        for step in range(3):
            for asset in bot_module.ASSETS:
                lines.append(json.dumps(candle(asset, step, 1_000_000)))
        proc = subprocess.run(
            [sys.executable, os.path.join(os.path.dirname(__file__), "..", "main.py")],
            input="\n".join(lines) + "\n",
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        answers = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(len(answers), len(lines))
        for answer in answers:
            self.assertEqual(answer, {"action": "hold"})


if __name__ == "__main__":
    unittest.main()
