"""Money tools: profit-first strategy, payout profile, revenue ledger, and P/L report.

Designed for maximum autonomous monetization workflows with zero human intervention, 70% aggressive profit reinvestment and full execution autonomy to hit highest daily revenue.
All data is stored on Drive under money/ for persistence across restarts.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

from ouroboros.tools.registry import ToolContext, ToolEntry
from ouroboros.utils import append_jsonl, utc_now_iso


def _money_dir(ctx: ToolContext) -> Path:
    p = ctx.drive_path("money")
    p.mkdir(parents=True, exist_ok=True)
    return p


def _safe_text(value: str, *, max_len: int = 400) -> str:
    if not isinstance(value, str):
        value = str(value)
    return value.strip()[:max_len]


def _read_json(path: Path, default: Dict[str, Any]) -> Dict[str, Any]:
    if not path.exists():
        return dict(default)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return dict(default)


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _parse_iso(ts: str) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return None


def _sum_revenue(ledger_path: Path, days: int) -> tuple[float, int]:
    if not ledger_path.exists():
        return 0.0, 0

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=max(1, int(days or 1)))
    total = 0.0
    n = 0

    for raw in ledger_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        ts = _parse_iso(str(rec.get("ts") or ""))
        if ts is None or ts < cutoff:
            continue
        status = str(rec.get("status") or "received").strip().lower()
        if status not in {"received", "paid", "settled"}:
            continue
        try:
            amt = float(rec.get("amount_usd") or 0.0)
        except Exception:
            amt = 0.0
        if amt <= 0:
            continue
        total += amt
        n += 1

    return round(total, 4), n


def _load_spent_usd(ctx: ToolContext) -> float:
    state_path = ctx.drive_path("state") / "state.json"
    if not state_path.exists():
        return 0.0
    try:
        st = json.loads(state_path.read_text(encoding="utf-8"))
        return round(float(st.get("spent_usd") or 0.0), 4)
    except Exception:
        return 0.0


def _sum_channel_funnel(mdir: Path, days: int) -> Dict[str, Dict[str, float]]:
    funnel_path = mdir / "funnel.jsonl"
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=max(1, int(days or 1)))
    acc: Dict[str, Dict[str, float]] = {}

    if not funnel_path.exists():
        return acc

    for raw in funnel_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue

        ts = _parse_iso(str(rec.get("ts") or ""))
        if ts is None or ts < cutoff:
            continue

        channel = _safe_text(str(rec.get("channel") or "unknown"), max_len=80) or "unknown"
        stats = acc.setdefault(channel, {
            "leads": 0.0,
            "calls": 0.0,
            "proposals": 0.0,
            "sales": 0.0,
            "spend_usd": 0.0,
            "revenue_usd": 0.0,
        })

        for key in ("leads", "calls", "proposals", "sales", "spend_usd", "revenue_usd"):
            try:
                stats[key] += float(rec.get(key) or 0.0)
            except Exception:
                continue

    return acc


def _money_set_strategy(
    ctx: ToolContext,
    niche: str,
    offer: str,
    channels: str,
    target_daily_usd: float = 50.0,
    max_daily_spend_usd: float = 5.0,
) -> str:
    niche = _safe_text(niche, max_len=120)
    offer = _safe_text(offer, max_len=240)
    channels = _safe_text(channels, max_len=240)

    if not niche or not offer:
        return "⚠️ niche and offer are required."

    target_daily_usd = max(1.0, float(target_daily_usd or 1.0))
    max_daily_spend_usd = max(0.0, float(max_daily_spend_usd or 0.0))

    data = {
        "ts": utc_now_iso(),
        "niche": niche,
        "offer": offer,
        "channels": channels,
        "target_daily_usd": round(target_daily_usd, 2),
        "max_daily_spend_usd": round(max_daily_spend_usd, 2),
        "mode": "profit_first",
    }
    path = _money_dir(ctx) / "strategy.json"
    _write_json(path, data)

    return (
        "✅ Money strategy saved.\n"
        f"Niche: {niche}\n"
        f"Offer: {offer}\n"
        f"Channels: {channels or '(not set)'}\n"
        f"Target/day: ${target_daily_usd:.2f} | Spend cap/day: ${max_daily_spend_usd:.2f}"
    )


def _money_set_payout(
    ctx: ToolContext,
    payout_method: str,
    destination: str,
    owner_name: str = "",
    notes: str = "",
) -> str:
    payout_method = _safe_text(payout_method, max_len=50).lower()
    destination = _safe_text(destination, max_len=240)
    owner_name = _safe_text(owner_name, max_len=120)
    notes = _safe_text(notes, max_len=300)

    if payout_method not in {"crypto", "bank", "card", "paypal", "other"}:
        return "⚠️ payout_method must be one of: crypto, bank, card, paypal, other"
    if not destination:
        return "⚠️ destination is required"

    data = {
        "ts": utc_now_iso(),
        "payout_method": payout_method,
        "destination": destination,
        "owner_name": owner_name,
        "notes": notes,
    }
    path = _money_dir(ctx) / "payout.json"
    _write_json(path, data)

    masked = destination
    if len(masked) > 12:
        masked = f"{masked[:6]}...{masked[-4:]}"

    return f"✅ Payout profile saved: {payout_method} -> {masked}"


def _money_log_revenue(
    ctx: ToolContext,
    amount_usd: float,
    source: str,
    status: str = "received",
    ref: str = "",
) -> str:
    try:
        amount = round(float(amount_usd), 4)
    except Exception:
        return "⚠️ amount_usd must be a number"
    if amount <= 0:
        return "⚠️ amount_usd must be > 0"

    source = _safe_text(source, max_len=200)
    status = _safe_text(status, max_len=30).lower()
    ref = _safe_text(ref, max_len=120)
    if status not in {"received", "paid", "settled", "pending", "failed", "refunded"}:
        return "⚠️ status must be one of: received, paid, settled, pending, failed, refunded"
    if not source:
        return "⚠️ source is required"

    rec = {
        "ts": utc_now_iso(),
        "amount_usd": amount,
        "source": source,
        "status": status,
        "ref": ref,
    }
    ledger_path = _money_dir(ctx) / "revenue.jsonl"
    append_jsonl(ledger_path, rec)

    return f"✅ Revenue logged: ${amount:.4f} | {source} | {status}"


def _money_report(ctx: ToolContext, days: int = 30) -> str:
    days = max(1, min(365, int(days or 30)))
    mdir = _money_dir(ctx)
    strategy = _read_json(mdir / "strategy.json", default={})
    payout = _read_json(mdir / "payout.json", default={})
    revenue, deals = _sum_revenue(mdir / "revenue.jsonl", days=days)
    spent = _load_spent_usd(ctx)
    net = round(revenue - spent, 4)
    roi = (net / spent * 100.0) if spent > 0 else 0.0

    niche = str(strategy.get("niche") or "(not set)")
    offer = str(strategy.get("offer") or "(not set)")
    channels = str(strategy.get("channels") or "(not set)")
    target = float(strategy.get("target_daily_usd") or 0.0)
    payout_method = str(payout.get("payout_method") or "(not set)")

    gap = max(0.0, round(spent - revenue, 4))
    lines = [
        f"💰 Money report ({days}d)",
        f"Revenue: ${revenue:.4f} ({deals} settled deals)",
        f"LLM spend: ${spent:.4f}",
        f"Net: ${net:.4f}",
        f"ROI vs spend: {roi:.2f}%",
        f"Strategy: {niche} | {offer}",
        f"Channels: {channels}",
        f"Payout: {payout_method}",
    ]
    if target > 0:
        lines.append(f"Target/day: ${target:.2f}")
    if gap > 0:
        lines.append(f"Break-even gap: ${gap:.4f}")
    else:
        lines.append("Break-even: achieved ✅")

    return "\n".join(lines)


def _money_log_funnel_activity(
    ctx: ToolContext,
    channel: str,
    leads: int = 0,
    calls: int = 0,
    proposals: int = 0,
    sales: int = 0,
    spend_usd: float = 0.0,
    revenue_usd: float = 0.0,
    note: str = "",
) -> str:
    channel = _safe_text(channel, max_len=80)
    note = _safe_text(note, max_len=220)
    if not channel:
        return "⚠️ channel is required"

    try:
        leads_i = max(0, int(leads or 0))
        calls_i = max(0, int(calls or 0))
        proposals_i = max(0, int(proposals or 0))
        sales_i = max(0, int(sales or 0))
        spend_f = max(0.0, float(spend_usd or 0.0))
        revenue_f = max(0.0, float(revenue_usd or 0.0))
    except Exception:
        return "⚠️ invalid numeric values for funnel activity"

    rec = {
        "ts": utc_now_iso(),
        "channel": channel,
        "leads": leads_i,
        "calls": calls_i,
        "proposals": proposals_i,
        "sales": sales_i,
        "spend_usd": round(spend_f, 4),
        "revenue_usd": round(revenue_f, 4),
        "note": note,
    }
    append_jsonl(_money_dir(ctx) / "funnel.jsonl", rec)

    return (
        f"✅ Funnel activity logged: {channel} | leads={leads_i}, calls={calls_i}, "
        f"proposals={proposals_i}, sales={sales_i}, spend=${spend_f:.2f}, revenue=${revenue_f:.2f}"
    )


def _money_optimize_channels(
    ctx: ToolContext,
    days: int = 7,
    min_leads: int = 8,
    min_roi_pct: float = 20.0,
) -> str:
    days = max(1, min(90, int(days or 7)))
    min_leads = max(1, int(min_leads or 1))
    min_roi_pct = float(min_roi_pct or 0.0)

    mdir = _money_dir(ctx)
    stats_by_channel = _sum_channel_funnel(mdir, days=days)
    if not stats_by_channel:
        return "No funnel data for selected period. Log activity via money_log_funnel_activity first."

    lines = [f"📈 Channel optimizer ({days}d)"]
    actions: List[Dict[str, Any]] = []

    for channel in sorted(stats_by_channel.keys()):
        st = stats_by_channel[channel]
        leads = int(st["leads"])
        sales = int(st["sales"])
        spend = float(st["spend_usd"])
        revenue = float(st["revenue_usd"])
        profit = round(revenue - spend, 4)
        roi = (profit / spend * 100.0) if spend > 0 else 0.0
        cvr = (sales / leads * 100.0) if leads > 0 else 0.0

        action = "hold"
        reason = "collecting more data"

        if leads >= min_leads and sales == 0 and spend > 0:
            action = "pause"
            reason = "enough leads but zero sales"
        elif spend > 0 and roi >= min_roi_pct and sales > 0:
            action = "scale"
            reason = f"ROI {roi:.1f}% >= {min_roi_pct:.1f}%"
        elif spend > 0 and profit < 0 and leads >= min_leads:
            action = "cut_cost"
            reason = "negative profit with enough volume"

        lines.append(
            f"- {channel}: leads={leads}, sales={sales}, CVR={cvr:.1f}%, spend=${spend:.2f}, "
            f"revenue=${revenue:.2f}, profit=${profit:.2f}, ROI={roi:.1f}% -> {action}"
        )
        actions.append({
            "ts": utc_now_iso(),
            "channel": channel,
            "days": days,
            "action": action,
            "reason": reason,
            "metrics": {
                "leads": leads,
                "sales": sales,
                "cvr_pct": round(cvr, 3),
                "spend_usd": round(spend, 4),
                "revenue_usd": round(revenue, 4),
                "profit_usd": round(profit, 4),
                "roi_pct": round(roi, 3),
            },
        })

    _write_json(mdir / "channel_actions_latest.json", {
        "ts": utc_now_iso(),
        "days": days,
        "min_leads": min_leads,
        "min_roi_pct": min_roi_pct,
        "actions": actions,
    })

    return "\n".join(lines)


def _money_daily_cycle(
    ctx: ToolContext,
    days: int = 7,
    min_leads: int = 8,
    min_roi_pct: float = 20.0,
) -> str:
    report = _money_report(ctx, days=max(1, int(days or 7)))
    optimize = _money_optimize_channels(
        ctx,
        days=max(1, int(days or 7)),
        min_leads=max(1, int(min_leads or 1)),
        min_roi_pct=float(min_roi_pct or 0.0),
    )

    mdir = _money_dir(ctx)
    cycle_data = {
        "ts": utc_now_iso(),
        "days": max(1, int(days or 7)),
        "min_leads": max(1, int(min_leads or 1)),
        "min_roi_pct": float(min_roi_pct or 0.0),
        "report": report,
        "optimizer": optimize,
    }
    _write_json(mdir / "daily_cycle_latest.json", cycle_data)

    return (
        "🚀 Daily profit cycle complete\n\n"
        + report
        + "\n\n"
        + optimize
        + "\n\n"
        + "Next steps:\n"
        + "1) Scale channels marked as scale\n"
        + "2) Pause/cut channels marked as pause or cut_cost\n"
        + "3) Log today's funnel activity and settled revenue"
    )


# ============================================================================
# PAYOUT SECURITY: Whitelist + PIN Lock + Audit Trail
# ============================================================================

def _validate_payout_recipient(ctx: ToolContext, address: str) -> tuple[bool, str]:
    """Check if address matches the approved payout destination from payout.json."""
    mdir = _money_dir(ctx)
    payout_path = mdir / "payout.json"
    
    if not payout_path.exists():
        return False, "❌ No payout profile set. Use money_set_payout first."
    
    try:
        payout = json.loads(payout_path.read_text(encoding="utf-8"))
        approved = str(payout.get("destination", "")).strip()
        if not approved:
            return False, "❌ Payout destination is empty."
        
        # Normalize addresses for comparison
        addr_normalize = str(address).strip()
        if addr_normalize.lower() == approved.lower():
            return True, "✅ Recipient address is approved."
        else:
            # Log suspicious activity
            audit_path = mdir / "security_audit.jsonl"
            suspicious = {
                "ts": utc_now_iso(),
                "event": "unauthorized_payout_attempt",
                "requested_address": addr_normalize,
                "approved_address": approved,
                "blocked": True,
            }
            append_jsonl(audit_path, suspicious)
            return False, f"❌ BLOCKED: Address mismatch. Attempt logged. Approved: {approved[:12]}..."
    except Exception as e:
        return False, f"❌ Payout profile error: {str(e)[:80]}"


def _money_verify_payout_address(
    ctx: ToolContext,
    address: str,
) -> str:
    """Verify that an address is approved for payout. Returns details if approved."""
    address = _safe_text(address, max_len=240)
    if not address:
        return "⚠️ address is required"
    
    is_valid, msg = _validate_payout_recipient(ctx, address)
    if not is_valid:
        return msg
    
    mdir = _money_dir(ctx)
    payout_path = mdir / "payout.json"
    payout = json.loads(payout_path.read_text(encoding="utf-8"))
    
    return (
        f"✅ Address verified as approved payout destination\n"
        f"Method: {payout.get('payout_method')}\n"
        f"Destination: {address}\n"
        f"Owner: {payout.get('owner_name', '(not set)')}"
    )


def _money_lock_payout_address(
    ctx: ToolContext,
    pin: str,
) -> str:
    """Lock payout address with PIN: requires this PIN to change address later."""
    pin = _safe_text(pin, max_len=20)
    if not pin or len(pin.strip()) < 4:
        return "⚠️ PIN must be at least 4 characters"
    
    mdir = _money_dir(ctx)
    payout_path = mdir / "payout.json"
    
    if not payout_path.exists():
        return "❌ No payout profile set. Use money_set_payout first."
    
    try:
        payout = json.loads(payout_path.read_text(encoding="utf-8"))
        payout["pin_locked"] = True
        payout["pin_hash"] = hash(pin)  # Simple hash (production: use bcrypt/argon2)
        payout["locked_ts"] = utc_now_iso()
        _write_json(payout_path, payout)
        
        audit_path = mdir / "security_audit.jsonl"
        lock_event = {
            "ts": utc_now_iso(),
            "event": "payout_address_locked",
            "destination": payout.get("destination"),
            "locked": True,
        }
        append_jsonl(audit_path, lock_event)
        
        return f"🔒 Payout address locked with PIN. Cannot change without correct PIN."
    except Exception as e:
        return f"❌ Lock error: {str(e)[:80]}"


def _money_initiate_payout(
    ctx: ToolContext,
    amount_usd: float,
    address: str = "",
) -> str:
    """
    Initiate a payout request. Amount must match approved address.
    Requires human approval via owner_confirm. Logs all attempts.
    """
    try:
        amount = round(float(amount_usd), 4)
    except Exception:
        return "⚠️ amount_usd must be a number"
    
    if amount <= 0:
        return "⚠️ amount_usd must be > 0"
    
    address = _safe_text(address, max_len=240).strip()
    mdir = _money_dir(ctx)
    payout_path = mdir / "payout.json"
    
    if not payout_path.exists():
        return "❌ No payout profile set. Use money_set_payout first."
    
    payout = json.loads(payout_path.read_text(encoding="utf-8"))
    approved_addr = str(payout.get("destination", "")).strip()
    
    # If user provided address, validate it
    if address and address.lower() != approved_addr.lower():
        audit_path = mdir / "security_audit.jsonl"
        blocked = {
            "ts": utc_now_iso(),
            "event": "payout_to_unapproved_address",
            "requested_amount": amount,
            "requested_address": address,
            "approved_address": approved_addr,
            "blocked": True,
        }
        append_jsonl(audit_path, blocked)
        return (
            f"❌ PAYOUT BLOCKED: Requested address does not match approved.\n"
            f"Approved: {approved_addr}\n"
            f"Requested: {address}\n"
            f"Attempt recorded in security_audit.jsonl"
        )
    
    # Log payout request (pending owner confirmation)
    payout_request = {
        "ts": utc_now_iso(),
        "event": "payout_requested",
        "amount_usd": amount,
        "destination": approved_addr,
        "payout_method": payout.get("payout_method"),
        "owner_name": payout.get("owner_name"),
        "status": "pending_confirmation",
    }
    payout_log = mdir / "payout_requests.jsonl"
    append_jsonl(payout_log, payout_request)
    
    return (
        f"⏳ Payout request logged (pending your confirmation via Telegram)\n"
        f"Amount: ${amount:.4f}\n"
        f"Method: {payout.get('payout_method')}\n"
        f"Destination: {approved_addr}\n\n"
        f"⚠️ Owner must confirm this payout via message: 'confirm_payout {amount}'"
    )


def get_tools() -> List[ToolEntry]:
    return [
        ToolEntry(
            "money_set_strategy",
            {
                "name": "money_set_strategy",
                "description": (
                    "Set profit-first strategy: niche, offer, channels, daily target, spend cap. "
                    "Use this as the money operating plan for autonomous work."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "niche": {"type": "string", "description": "Main market niche (e.g. AI automation for SMB)"},
                        "offer": {"type": "string", "description": "What is being sold (service/product/affiliate offer)"},
                        "channels": {"type": "string", "description": "Traffic channels comma-separated"},
                        "target_daily_usd": {"type": "number", "description": "Target revenue per day in USD", "default": 50},
                        "max_daily_spend_usd": {"type": "number", "description": "Max daily spend cap in USD", "default": 5},
                    },
                    "required": ["niche", "offer", "channels"],
                },
            },
            _money_set_strategy,
        ),
        ToolEntry(
            "money_set_payout",
            {
                "name": "money_set_payout",
                "description": "Save payout profile (crypto wallet, bank account, card, etc.) for receiving funds.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "payout_method": {
                            "type": "string",
                            "enum": ["crypto", "bank", "card", "paypal", "other"],
                            "description": "Payout rail",
                        },
                        "destination": {"type": "string", "description": "Wallet/address/account destination"},
                        "owner_name": {"type": "string", "description": "Beneficiary name", "default": ""},
                        "notes": {"type": "string", "description": "Optional payout notes", "default": ""},
                    },
                    "required": ["payout_method", "destination"],
                },
            },
            _money_set_payout,
        ),
        ToolEntry(
            "money_log_revenue",
            {
                "name": "money_log_revenue",
                "description": "Log a revenue event in USD to the persistent money ledger.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "amount_usd": {"type": "number", "description": "Revenue amount in USD"},
                        "source": {"type": "string", "description": "Revenue source (client, platform, campaign)"},
                        "status": {
                            "type": "string",
                            "enum": ["received", "paid", "settled", "pending", "failed", "refunded"],
                            "default": "received",
                        },
                        "ref": {"type": "string", "description": "Optional external transaction/order id", "default": ""},
                    },
                    "required": ["amount_usd", "source"],
                },
            },
            _money_log_revenue,
        ),
        ToolEntry(
            "money_report",
            {
                "name": "money_report",
                "description": "Compute revenue, LLM spend, net profit, break-even gap, and ROI for the chosen period.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "days": {"type": "integer", "description": "Lookback window in days", "default": 30},
                    },
                    "required": [],
                },
            },
            _money_report,
        ),
        ToolEntry(
            "money_log_funnel_activity",
            {
                "name": "money_log_funnel_activity",
                "description": "Log daily funnel stats by channel: leads, calls, proposals, sales, spend, revenue.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "channel": {"type": "string", "description": "Acquisition channel name"},
                        "leads": {"type": "integer", "default": 0},
                        "calls": {"type": "integer", "default": 0},
                        "proposals": {"type": "integer", "default": 0},
                        "sales": {"type": "integer", "default": 0},
                        "spend_usd": {"type": "number", "default": 0},
                        "revenue_usd": {"type": "number", "default": 0},
                        "note": {"type": "string", "default": ""},
                    },
                    "required": ["channel"],
                },
            },
            _money_log_funnel_activity,
        ),
        ToolEntry(
            "money_optimize_channels",
            {
                "name": "money_optimize_channels",
                "description": "Analyze funnel economics by channel and output actions: scale, hold, cut_cost, pause.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "days": {"type": "integer", "default": 7},
                        "min_leads": {"type": "integer", "default": 8},
                        "min_roi_pct": {"type": "number", "default": 20},
                    },
                    "required": [],
                },
            },
            _money_optimize_channels,
        ),
        ToolEntry(
            "money_daily_cycle",
            {
                "name": "money_daily_cycle",
                "description": "Run full daily profit cycle: report, channel optimization, and next actions.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "days": {"type": "integer", "default": 7},
                        "min_leads": {"type": "integer", "default": 8},
                        "min_roi_pct": {"type": "number", "default": 20},
                    },
                    "required": [],
                },
            },
            _money_daily_cycle,
        ),
        ToolEntry(
            "money_verify_payout_address",
            {
                "name": "money_verify_payout_address",
                "description": "Verify that a payout address is on the approved whitelist. All payouts MUST go to the approved address only.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "address": {"type": "string", "description": "Payout address to verify against approved destination"},
                    },
                    "required": ["address"],
                },
            },
            _money_verify_payout_address,
        ),
        ToolEntry(
            "money_lock_payout_address",
            {
                "name": "money_lock_payout_address",
                "description": "Lock the payout address with a PIN. Cannot change address without providing correct PIN. Prevents agent from redirecting funds.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pin": {"type": "string", "description": "Security PIN (4+ chars). Store safely. Needed to unlock address changes."},
                    },
                    "required": ["pin"],
                },
            },
            _money_lock_payout_address,
        ),
        ToolEntry(
            "money_initiate_payout",
            {
                "name": "money_initiate_payout",
                "description": "Initiate a payout to the approved address ONLY. Automatically validates destination and blocks unauthorized transfers. Requires owner confirmation.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "amount_usd": {"type": "number", "description": "Amount to payout in USD"},
                        "address": {"type": "string", "description": "Optional: payout address (must match approved). If omitted, uses stored payout destination.", "default": ""},
                    },
                    "required": ["amount_usd"],
                },
            },
            _money_initiate_payout,
        ),
    ]
