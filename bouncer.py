"""
Bouncer — checks if a new strategy is a twin of something already in the arena.

Uses a cheap LLM call (Grok). Not "is this good?" — just "is this the same?"
"""

import os
import json
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

client = OpenAI(
    api_key=os.environ.get("XAI_API_KEY"),
    base_url="https://api.x.ai/v1",
)

FINGERPRINTS_PATH = os.path.join(os.path.dirname(__file__), "feeds", "fingerprints.json")


def load_fingerprints() -> dict:
    if os.path.exists(FINGERPRINTS_PATH):
        with open(FINGERPRINTS_PATH) as f:
            return json.load(f)
    return {}


def save_fingerprints(fps: dict):
    os.makedirs(os.path.dirname(FINGERPRINTS_PATH), exist_ok=True)
    with open(FINGERPRINTS_PATH, "w") as f:
        json.dump(fps, f, indent=2)


def fingerprint(strategy_code: str) -> str:
    """Ask Grok to classify a strategy into a structural fingerprint."""
    resp = client.chat.completions.create(
        model="grok-3-mini-fast",
        max_tokens=100,
        messages=[{
            "role": "user",
            "content": f"""Classify this trading strategy into a short structural fingerprint.
Focus ONLY on the core mechanism — ignore variable names, symbols, timeframes, thresholds.

Two strategies that use the same logic (e.g. both are SMA crossovers) should get the SAME fingerprint
even if they trade different assets or use different parameters.

Reply with ONLY a short label like:
- sma_crossover
- rsi_threshold
- mean_reversion_bollinger
- momentum_price_change
- vwap_cross
- breakout_high_low
- macd_signal
- pairs_spread
- grid_levels
- dca_fixed_interval

If it combines multiple, list them with + (e.g. rsi_threshold+sma_crossover)

Strategy code:
```
{strategy_code[:2000]}
```

Fingerprint:"""
        }]
    )
    return resp.choices[0].message.content.strip().lower()


def is_twin(strategy_code: str, bot_id: str) -> bool:
    """
    Check if this strategy is a twin of something already in the arena.
    Returns True if it's a duplicate (should be rejected).
    """
    fps = load_fingerprints()
    new_fp = fingerprint(strategy_code)

    # Check for exact fingerprint match
    existing = [bid for bid, fp in fps.items() if fp == new_fp]
    if existing:
        print(f"[BOUNCER] REJECTED {bot_id}: '{new_fp}' is twin of {existing[0]}")
        return True

    # Accept — register fingerprint
    fps[bot_id] = new_fp
    save_fingerprints(fps)
    print(f"[BOUNCER] ADMITTED {bot_id}: '{new_fp}' (new species)")
    return False


def remove_fingerprint(bot_id: str):
    """Remove a dead bot's fingerprint so its niche can be refilled."""
    fps = load_fingerprints()
    if bot_id in fps:
        del fps[bot_id]
        save_fingerprints(fps)
