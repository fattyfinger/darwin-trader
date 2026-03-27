"""Quick status check — run anytime to see the arena."""

import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from arena import Arena

arena = Arena()
print(arena.status())
print()

living = arena.get_living()
dead = [b for b in arena.bots.values() if not b.alive]

total_pnl = sum(b.pnl for b in living)
total_alloc = sum(b.allocation for b in living)
total_trades = sum(b.trades for b in living)

print(f"Total allocated: ${total_alloc:.2f}")
print(f"Total P&L:       ${total_pnl:+.2f}")
print(f"Total trades:    {total_trades}")
print(f"Alive:           {len(living)}")
print(f"Dead:            {len(dead)}")

if living:
    best = max(living, key=lambda b: b.pnl)
    worst = min(living, key=lambda b: b.pnl)
    print(f"\nBest:  {best.strategy_name} (${best.pnl:+.2f}, {best.trades} trades)")
    print(f"Worst: {worst.strategy_name} (${worst.pnl:+.2f}, {worst.trades} trades)")

    protected = [b for b in living if b.trades < 50]
    if protected:
        print(f"\nProtected (< 50 trades): {len(protected)}")
        for b in protected:
            print(f"  {b.strategy_name}: {b.trades} trades, ${b.pnl:+.2f}")
