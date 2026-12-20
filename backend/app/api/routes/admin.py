from datetime import datetime, timedelta, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, record_audit_log, require_admin_or_support, require_super_admin
from app.core.security import encrypt_secret, mask_secret
from app.db.init_db import ensure_saas_defaults
from app.db.models import (
    AuditLog,
    BinanceConnection,
    GlobalAIProvider,
    GlobalTradingSettings,
    PaymentRecord,
    SubscriptionPlan,
    SystemLog,
    Trade,
    User,
    UserSettings,
    UserSubscription,
    WorkerHealth,
)
from app.db.session import get_db

router = APIRouter(tags=["Super Admin & SaaS"])


class AdminUserUpdate(BaseModel):
    is_active: Optional[bool] = None
    is_suspended: Optional[bool] = None
    real_trading_allowed: Optional[bool] = None
    role: Optional[str] = None
    plan_code: Optional[str] = None
    force_stop_engine: Optional[bool] = None


class GlobalSettingsUpdate(BaseModel):
    max_global_risk_per_trade_pct: Optional[float] = None
    max_global_daily_loss_pct: Optional[float] = None
    max_global_concurrent_positions: Optional[int] = None
    max_global_daily_trades: Optional[int] = None
    global_trading_paused: Optional[bool] = None
    global_kill_switch: Optional[bool] = None


class GlobalAIUpdate(BaseModel):
    enabled: Optional[bool] = None
    api_key: Optional[str] = None
    model_name: Optional[str] = None


class PlanCreate(BaseModel):
    code: str
    name: str
    monthly_price_inr: float = 0.0
    yearly_price_inr: float = 0.0
    max_daily_trades: int = 5
    max_capital_inr: float = 10000.0
    real_trading_eligible: bool = False


class UpgradeRequest(BaseModel):
    plan_code: str
    billing_cycle: str = "monthly"
    provider_payment_id: Optional[str] = None


@router.get("/api/admin/overview")
def admin_overview(admin: User = Depends(require_admin_or_support), db: Session = Depends(get_db)):
    ensure_saas_defaults(db)
    users = db.query(User).all()
    settings_all = db.query(UserSettings).all()
    conns = db.query(BinanceConnection).filter(BinanceConnection.status == "CONNECTED").all()
    trades_count = db.query(Trade).count()
    verified_payments = db.query(PaymentRecord).filter(PaymentRecord.status == "VERIFIED").all()
    revenue_inr = sum(p.amount_inr for p in verified_payments)
    worker = db.query(WorkerHealth).filter(WorkerHealth.worker_name == "primary_trading_worker").first()
    global_ai = db.query(GlobalAIProvider).all()
    recent_errors = db.query(SystemLog).filter(SystemLog.level == "ERROR").order_by(SystemLog.created_at.desc()).limit(10).all()

    return {
        "total_users": len(users),
        "active_users": sum(1 for u in users if u.is_active and not u.is_suspended),
        "suspended_users": sum(1 for u in users if u.is_suspended),
        "currently_trading_users": sum(1 for s in settings_all if s.bot_status == "RUNNING"),
        "demo_users": sum(1 for s in settings_all if s.trading_mode == "PAPER"),
        "real_users": sum(1 for s in settings_all if s.trading_mode == "LIVE"),
        "connected_exchanges": len(conns),
        "total_executed_trades": trades_count,
        "platform_revenue_inr": round(revenue_inr, 2),
        "worker_status": worker.status if worker else "STOPPED",
        "global_ai_health": [
            {
                "provider_key": g.provider_key,
                "display_name": g.display_name,
                "enabled": g.enabled,
                "status": g.status,
                "model_name": g.model_name,
                "total_calls": g.total_calls,
                "estimated_cost_usd": g.estimated_cost_usd,
            }
            for g in global_ai
        ],
        "recent_errors": [{"id": e.id, "component": e.component, "message": e.message, "created_at": e.created_at} for e in recent_errors],
    }


@router.get("/api/admin/users")
def admin_list_users(q: str = "", admin: User = Depends(require_admin_or_support), db: Session = Depends(get_db)):
    users = db.query(User).order_by(User.created_at.desc()).all()
    out = []
    for u in users:
        if q and q.lower() not in u.email.lower() and q.lower() not in u.username.lower():
            continue
        u_set = db.query(UserSettings).filter(UserSettings.user_id == u.id).first()
        sub = db.query(UserSubscription).filter(UserSubscription.user_id == u.id).first()
        conns = db.query(BinanceConnection).filter(BinanceConnection.user_id == u.id).all()
        out.append(
            {
                "id": u.id,
                "email": u.email,
                "username": u.username,
                "role": u.role,
                "is_active": u.is_active,
                "is_suspended": u.is_suspended,
                "real_trading_allowed": u.real_trading_allowed,
                "trading_mode": u_set.trading_mode if u_set else "PAPER",
                "bot_status": u_set.bot_status if u_set else "PAUSED",
                "plan_name": sub.plan.name if (sub and sub.plan) else "Free Demo Plan",
                "plan_code": sub.plan.code if (sub and sub.plan) else "FREE_DEMO",
                "exchange_status": next((c.status for c in conns if c.status == "CONNECTED"), "DISCONNECTED"),
                "last_login_at": u.last_login_at,
                "created_at": u.created_at,
            }
        )
    return out


@router.put("/api/admin/users/{user_id}")
def admin_update_user(
    user_id: int,
    payload: AdminUserUpdate,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="User not found.")

    if payload.is_active is not None:
        u.is_active = payload.is_active
    if payload.is_suspended is not None:
        u.is_suspended = payload.is_suspended
    if payload.real_trading_allowed is not None:
        u.real_trading_allowed = payload.real_trading_allowed
        if not payload.real_trading_allowed:
            u_set = db.query(UserSettings).filter(UserSettings.user_id == u.id).first()
            if u_set and u_set.trading_mode == "LIVE":
                u_set.trading_mode = "PAPER"
                u_set.live_trading_enabled = False
    if payload.role is not None and payload.role in ("SUPER_ADMIN", "TRADER", "SUPPORT"):
        u.role = payload.role
        u.is_admin = payload.role == "SUPER_ADMIN"
    if payload.force_stop_engine:
        u_set = db.query(UserSettings).filter(UserSettings.user_id == u.id).first()
        if u_set:
            u_set.bot_status = "STOPPED"
            u_set.new_trades_blocked = True
    if payload.plan_code:
        plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.code == payload.plan_code).first()
        if not plan:
            raise HTTPException(status_code=404, detail="Subscription plan not found.")
        sub = db.query(UserSubscription).filter(UserSubscription.user_id == u.id).first()
        if not sub:
            sub = UserSubscription(user_id=u.id, plan_id=plan.id, status="ACTIVE")
            db.add(sub)
        else:
            sub.plan_id = plan.id
            sub.status = "ACTIVE"
            sub.expires_at = datetime.now(timezone.utc) + timedelta(days=30)

    db.commit()
    record_audit_log(
        db, admin.id, "ADMIN_UPDATE_USER", "user", str(u.id),
        details=payload.model_dump(exclude_unset=True), request=request,
    )
    return {"ok": True, "user_id": u.id}


@router.get("/api/admin/global-settings")
def get_global_settings(admin: User = Depends(require_admin_or_support), db: Session = Depends(get_db)):
    ensure_saas_defaults(db)
    db.commit()
    return db.query(GlobalTradingSettings).first()


@router.put("/api/admin/global-settings")
def update_global_settings(
    payload: GlobalSettingsUpdate,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    ensure_saas_defaults(db)
    g = db.query(GlobalTradingSettings).first()
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(g, k, v)
    db.commit()
    db.refresh(g)
    record_audit_log(db, admin.id, "UPDATE_GLOBAL_SETTINGS", "global_trading_settings", str(g.id), request=request)
    return g


@router.get("/api/admin/global-ai")
def list_global_ai(admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    ensure_saas_defaults(db)
    db.commit()
    rows = db.query(GlobalAIProvider).all()
    return [
        {
            "provider_key": r.provider_key,
            "display_name": r.display_name,
            "enabled": r.enabled,
            "has_api_key": bool(r.encrypted_api_key),
            "key_mask": r.key_mask,
            "model_name": r.model_name,
            "status": r.status,
            "total_calls": r.total_calls,
            "estimated_cost_usd": r.estimated_cost_usd,
        }
        for r in rows
    ]


@router.put("/api/admin/global-ai/{provider_key}")
def update_global_ai(
    provider_key: str,
    payload: GlobalAIUpdate,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    r = db.query(GlobalAIProvider).filter(GlobalAIProvider.provider_key == provider_key).first()
    if not r:
        raise HTTPException(status_code=404, detail="Global AI provider not found.")
    if payload.enabled is not None:
        r.enabled = payload.enabled
    if payload.model_name is not None:
        r.model_name = payload.model_name
    if payload.api_key is not None and payload.api_key.strip():
        r.encrypted_api_key = encrypt_secret(payload.api_key.strip())
        r.key_mask = mask_secret(payload.api_key.strip())
        r.status = "CONFIGURED"
    db.commit()
    record_audit_log(db, admin.id, "UPDATE_GLOBAL_AI", "global_ai_provider", provider_key, request=request)
    return {"ok": True}


@router.get("/api/admin/audit-logs")
def admin_audit_logs(limit: int = 100, admin: User = Depends(require_admin_or_support), db: Session = Depends(get_db)):
    return db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()


@router.get("/api/subscription/plans")
def list_plans(db: Session = Depends(get_db)):
    ensure_saas_defaults(db)
    db.commit()
    return db.query(SubscriptionPlan).filter(SubscriptionPlan.is_active.is_(True)).all()


@router.get("/api/subscription/me")
def my_subscription(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = db.query(UserSubscription).filter(UserSubscription.user_id == current_user.id).first()
    payments = db.query(PaymentRecord).filter(PaymentRecord.user_id == current_user.id).order_by(PaymentRecord.created_at.desc()).all()
    return {"subscription": sub, "plan": sub.plan if sub else None, "payments": payments}


@router.post("/api/subscription/request-upgrade")
def request_plan_upgrade(
    payload: UpgradeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.code == payload.plan_code).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found.")
    amt = plan.yearly_price_inr if payload.billing_cycle == "yearly" else plan.monthly_price_inr
    rec = PaymentRecord(
        user_id=current_user.id,
        plan_id=plan.id,
        amount_inr=amt,
        provider="manual_verified",
        provider_payment_id=payload.provider_payment_id,
        status="PENDING",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {"ok": True, "payment_id": rec.id, "status": "PENDING", "message": "Upgrade recorded as PENDING until payment is verified."}


@router.post("/api/admin/payments/{payment_id}/verify")
def verify_payment(
    payment_id: int,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    p = db.query(PaymentRecord).filter(PaymentRecord.id == payment_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Payment record not found.")
    p.status = "VERIFIED"
    sub = db.query(UserSubscription).filter(UserSubscription.user_id == p.user_id).first()
    if sub:
        sub.plan_id = p.plan_id
        sub.status = "ACTIVE"
        sub.expires_at = datetime.now(timezone.utc) + timedelta(days=30)
    db.commit()
    record_audit_log(db, admin.id, "VERIFY_PAYMENT", "payment", str(p.id), request=request)
    return {"ok": True, "status": "VERIFIED"}
