"""Alert rules, alert history, ack/snooze, and test-channel endpoints."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import desc, select

from alerter.channels import dispatch_with_retry
from api.auth import RequireAdmin, RequireRead
from api.mode import RequestMode
from api.rate_limit import enforce_rate_limit, get_read_limit
from api.schemas import AlertRuleCreate, AlertRulePatch, AlertRulesResponse, AlertsResponse
from risk_engine.db import AlertModel, AlertRuleModel, AuditLogModel

router = APIRouter(prefix="/v1", tags=["alerts"])


class TestChannelRequest(BaseModel):
    channel: str


class SnoozeRequest(BaseModel):
    minutes: int = 30


@router.get("/alert-rules", response_model=AlertRulesResponse)
async def list_alert_rules(request: Request, mode: RequestMode, api_key: str = RequireRead) -> AlertRulesResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        rows = (
            await session.execute(
                select(AlertRuleModel)
                .where(AlertRuleModel.data_source == mode)
                .order_by(AlertRuleModel.id.asc())
            )
        ).scalars().all()
    rules = [
        {
            "id": r.id,
            "name": r.name,
            "metric": r.metric,
            "operator": r.operator,
            "threshold": r.threshold,
            "clear_threshold": r.clear_threshold,
            "severity": r.severity,
            "scope_type": r.scope_type,
            "scope_value": r.scope_value,
            "channels": r.channels,
            "enabled": r.enabled,
            "data_source": r.data_source,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    return AlertRulesResponse(as_of=now, data_freshness_seconds=0.0, data_source=mode, rules=rules)


@router.post("/alert-rules")
async def create_alert_rule(
    body: AlertRuleCreate,
    request: Request,
    mode: RequestMode,
    api_key: str = RequireAdmin,
) -> dict[str, object]:
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        rule = AlertRuleModel(
            name=body.name,
            metric=body.metric,
            operator=body.operator,
            threshold=body.threshold,
            clear_threshold=body.clear_threshold,
            severity=body.severity,
            scope_type=body.scope_type,
            scope_value=body.scope_value,
            channels=body.channels,
            enabled=body.enabled,
            data_source=mode,
            created_at=now,
            updated_at=now,
        )
        session.add(rule)
        await session.flush()
        session.add(
            AuditLogModel(
                actor=api_key[:8],
                action="create_alert_rule",
                resource=f"alert_rule:{rule.id}",
                details={**body.model_dump(), "data_source": mode},
                created_at=now,
            )
        )
        await session.commit()
    return {
        "id": rule.id,
        "status": "created",
        "data_source": mode,
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
    }


@router.patch("/alert-rules/{rule_id}")
async def update_alert_rule(
    rule_id: int,
    body: AlertRulePatch,
    request: Request,
    api_key: str = RequireAdmin,
) -> dict[str, object]:
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        rule = (await session.execute(select(AlertRuleModel).where(AlertRuleModel.id == rule_id))).scalars().first()
        if rule is None:
            raise HTTPException(status_code=404, detail="Alert rule not found")
        updates = body.model_dump(exclude_none=True)
        for k, v in updates.items():
            setattr(rule, k, v)
        rule.updated_at = now
        session.add(
            AuditLogModel(
                actor=api_key[:8],
                action="update_alert_rule",
                resource=f"alert_rule:{rule_id}",
                details=updates,
                created_at=now,
            )
        )
        await session.commit()
    return {"id": rule_id, "status": "updated", "as_of": now.isoformat(), "data_freshness_seconds": 0.0}


@router.post("/alert-rules/test")
async def send_test_alert(
    body: TestChannelRequest,
    request: Request,
    api_key: str = RequireAdmin,
) -> dict[str, object]:
    now = datetime.now(UTC)
    ok, attempts, err = await dispatch_with_retry(
        body.channel,
        {
            "alert_id": 0,
            "severity": "info",
            "status": "active",
            "message": "Test alert from DeFi Protocol Risk Engine",
            "timestamp": now.isoformat(),
        },
        max_attempts=1,
    )
    return {
        "ok": ok,
        "channel": body.channel,
        "attempts": attempts,
        "error": err,
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
    }


@router.get("/alerts", response_model=AlertsResponse)
async def list_alerts(
    request: Request,
    mode: RequestMode,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    api_key: str = RequireRead,
) -> AlertsResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        q = (
            select(AlertModel)
            .where(AlertModel.data_source == mode)
            .order_by(desc(AlertModel.created_at))
            .limit(limit)
        )
        if status_filter:
            q = q.where(AlertModel.status == status_filter)
        rows = (await session.execute(q)).scalars().all()
    alerts = [
        {
            "id": a.id,
            "rule_id": a.rule_id,
            "scope_key": a.scope_key,
            "dedup_key": a.dedup_key,
            "severity": a.severity,
            "status": a.status,
            "message": a.message,
            "metric_value": a.metric_value,
            "threshold": a.threshold,
            "acknowledged_by": a.acknowledged_by,
            "snoozed_until": a.snoozed_until.isoformat() if a.snoozed_until else None,
            "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]
    return AlertsResponse(as_of=now, data_freshness_seconds=0.0, data_source=mode, alerts=alerts)


@router.post("/alerts/{alert_id}/ack")
async def acknowledge_alert(
    alert_id: int,
    request: Request,
    api_key: str = RequireRead,
) -> dict[str, object]:
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        alert = (await session.execute(select(AlertModel).where(AlertModel.id == alert_id))).scalars().first()
        if alert is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        alert.status = "acknowledged"
        alert.acknowledged_by = api_key[:8]
        alert.updated_at = now
        await session.commit()
    return {"id": alert_id, "status": "acknowledged", "as_of": now.isoformat(), "data_freshness_seconds": 0.0}


@router.post("/alerts/{alert_id}/snooze")
async def snooze_alert(
    alert_id: int,
    body: SnoozeRequest,
    request: Request,
    api_key: str = RequireRead,
) -> dict[str, object]:
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        alert = (await session.execute(select(AlertModel).where(AlertModel.id == alert_id))).scalars().first()
        if alert is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        alert.status = "snoozed"
        alert.snoozed_until = now + timedelta(minutes=body.minutes)
        alert.updated_at = now
        await session.commit()
    return {"id": alert_id, "status": "snoozed", "as_of": now.isoformat(), "data_freshness_seconds": 0.0}
