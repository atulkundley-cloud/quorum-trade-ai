from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional
from sqlalchemy.orm import Session

from app.db.init_db import provision_user_defaults
from app.db.models import AIModelConfig, AIProvider, GlobalAIProvider, User


@dataclass
class EffectiveAIProvider:
    id: int
    provider_key: str
    display_name: str
    enabled: bool
    encrypted_api_key: Optional[str]
    key_mask: str
    status: str
    model_name: str
    timeout_seconds: int
    max_retries: int
    temperature: float
    last_latency_ms: Optional[float]
    total_calls: int
    total_errors: int
    last_error: Optional[str]
    last_checked_at: Optional[datetime]
    is_admin_managed: bool
    db_provider: AIProvider


def resolve_effective_ai_providers(db: Session, user: User) -> List[EffectiveAIProvider]:
    """
    Return the effective AI providers for a user.
    - SUPER_ADMIN uses their own configured AIProvider rows.
    - TRADER users use their own key if explicitly set, otherwise inherit
      from GlobalAIProvider or the platform SUPER_ADMIN's configured AIProvider.
    """
    user_providers = db.query(AIProvider).filter(AIProvider.user_id == user.id).order_by(AIProvider.id).all()
    if len(user_providers) < 5:
        provision_user_defaults(db, user)
        user_providers = db.query(AIProvider).filter(AIProvider.user_id == user.id).order_by(AIProvider.id).all()

    admin_map: dict[str, AIProvider] = {}
    global_map: dict[str, GlobalAIProvider] = {}
    if user.role != "SUPER_ADMIN":
        admin_user = db.query(User).filter(User.role == "SUPER_ADMIN").order_by(User.id).first()
        if admin_user and admin_user.id != user.id:
            for ap in db.query(AIProvider).filter(AIProvider.user_id == admin_user.id).all():
                admin_map[ap.provider_key] = ap
        for gp in db.query(GlobalAIProvider).all():
            global_map[gp.provider_key] = gp

    result: List[EffectiveAIProvider] = []
    for p in user_providers:
        cfg = db.query(AIModelConfig).filter(AIModelConfig.provider_id == p.id, AIModelConfig.is_active.is_(True)).first()
        if p.encrypted_api_key or user.role == "SUPER_ADMIN":
            result.append(
                EffectiveAIProvider(
                    id=p.id,
                    provider_key=p.provider_key,
                    display_name=p.display_name,
                    enabled=p.enabled,
                    encrypted_api_key=p.encrypted_api_key,
                    key_mask=p.key_mask or "",
                    status=p.status,
                    model_name=cfg.model_name if cfg else "default",
                    timeout_seconds=cfg.timeout_seconds if cfg else 15,
                    max_retries=cfg.max_retries if cfg else 1,
                    temperature=cfg.temperature if cfg else 0.1,
                    last_latency_ms=p.last_latency_ms,
                    total_calls=p.total_calls,
                    total_errors=p.total_errors,
                    last_error=p.last_error,
                    last_checked_at=p.last_checked_at,
                    is_admin_managed=False,
                    db_provider=p,
                )
            )
            continue

        gp = global_map.get(p.provider_key)
        ap = admin_map.get(p.provider_key)
        if gp and gp.encrypted_api_key:
            result.append(
                EffectiveAIProvider(
                    id=p.id,
                    provider_key=p.provider_key,
                    display_name=p.display_name,
                    enabled=gp.enabled,
                    encrypted_api_key=gp.encrypted_api_key,
                    key_mask="Admin Managed",
                    status=gp.status,
                    model_name=gp.model_name or (cfg.model_name if cfg else "default"),
                    timeout_seconds=cfg.timeout_seconds if cfg else 15,
                    max_retries=cfg.max_retries if cfg else 1,
                    temperature=cfg.temperature if cfg else 0.1,
                    last_latency_ms=p.last_latency_ms,
                    total_calls=gp.total_calls,
                    total_errors=p.total_errors,
                    last_error=p.last_error,
                    last_checked_at=p.last_checked_at,
                    is_admin_managed=True,
                    db_provider=p,
                )
            )
        elif ap and ap.encrypted_api_key:
            ap_cfg = db.query(AIModelConfig).filter(AIModelConfig.provider_id == ap.id, AIModelConfig.is_active.is_(True)).first()
            result.append(
                EffectiveAIProvider(
                    id=p.id,
                    provider_key=p.provider_key,
                    display_name=p.display_name,
                    enabled=ap.enabled,
                    encrypted_api_key=ap.encrypted_api_key,
                    key_mask="Admin Managed",
                    status=ap.status,
                    model_name=ap_cfg.model_name if ap_cfg else (cfg.model_name if cfg else "default"),
                    timeout_seconds=ap_cfg.timeout_seconds if ap_cfg else 15,
                    max_retries=ap_cfg.max_retries if ap_cfg else 1,
                    temperature=ap_cfg.temperature if ap_cfg else 0.1,
                    last_latency_ms=ap.last_latency_ms,
                    total_calls=ap.total_calls,
                    total_errors=ap.total_errors,
                    last_error=ap.last_error,
                    last_checked_at=ap.last_checked_at,
                    is_admin_managed=True,
                    db_provider=p,
                )
            )
        else:
            result.append(
                EffectiveAIProvider(
                    id=p.id,
                    provider_key=p.provider_key,
                    display_name=p.display_name,
                    enabled=False,
                    encrypted_api_key=None,
                    key_mask="",
                    status="UNCONFIGURED",
                    model_name=cfg.model_name if cfg else "default",
                    timeout_seconds=cfg.timeout_seconds if cfg else 15,
                    max_retries=cfg.max_retries if cfg else 1,
                    temperature=cfg.temperature if cfg else 0.1,
                    last_latency_ms=p.last_latency_ms,
                    total_calls=p.total_calls,
                    total_errors=p.total_errors,
                    last_error=p.last_error,
                    last_checked_at=p.last_checked_at,
                    is_admin_managed=False,
                    db_provider=p,
                )
            )
    return result
