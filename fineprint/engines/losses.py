"""Transformer loss evaluation (total owning cost).

Method: USDA Rural Utilities Service Bulletin 1724E-301, "Evaluation of Large Power Transformer
Losses" (consistent with IEEE C57.120). The evaluated cost of a bid is its price plus each
guaranteed loss (kW) times its loss evaluation factor ($/kW). Factors come either from the bid
documents or from the bulletin's formulas with the buyer's own inputs.
https://www.rd.usda.gov/files/UEP_Bulletin_1724E-301.pdf
"""
from __future__ import annotations

from dataclasses import dataclass

HOURS_PER_YEAR = 8760


@dataclass
class LossInputs:
    system_investment_per_kw: float   # SI, $/kW (generation + transmission capacity)
    energy_cost_per_kwh: float        # EC', $/kWh (levelised)
    fixed_charge_rate: float          # FCR, decimal
    peak_responsibility: float        # K
    peak_load_ratio: float            # G = (peak MVA / rated MVA)^2
    transformer_loss_factor: float    # LFT
    auxiliary_loss_factor: float      # LFA


def factors_from_inputs(x: LossInputs) -> dict[str, float]:
    k2 = x.peak_responsibility ** 2
    nl = x.system_investment_per_kw + HOURS_PER_YEAR * x.energy_cost_per_kwh / x.fixed_charge_rate
    ll = (x.system_investment_per_kw * k2 * x.peak_load_ratio
          + HOURS_PER_YEAR * x.energy_cost_per_kwh * x.transformer_loss_factor * x.peak_load_ratio / x.fixed_charge_rate)
    aux = (x.system_investment_per_kw * k2
           + HOURS_PER_YEAR * x.energy_cost_per_kwh * x.auxiliary_loss_factor / x.fixed_charge_rate)
    return {"no_load": nl, "load": ll, "auxiliary": aux}


def evaluated_cost(bid_price: float, losses_kw: dict[str, float], factors: dict[str, float]) -> dict:
    parts = {"bid_price": bid_price}
    missing = []
    for k in ("no_load", "load", "auxiliary"):
        if k in losses_kw and k in factors:
            parts[f"{k}_cost"] = losses_kw[k] * factors[k]
        elif k in factors:
            missing.append(k)
    total = sum(parts.values())
    steps = [f"{k}: {losses_kw[k]} kW x ${factors[k]:,.2f}/kW = ${losses_kw[k]*factors[k]:,.2f}"
             for k in ("no_load", "load", "auxiliary") if k in losses_kw and k in factors]
    return {"parts": parts, "total": total, "missing_losses": missing, "steps": steps}
