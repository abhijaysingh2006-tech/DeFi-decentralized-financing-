# Operations Runbook

## Health Checks
- API: `GET http://localhost:8000/v1/health`
- Prometheus: `http://localhost:9090/-/healthy`
- Grafana: `http://localhost:3001/api/health`

## Common Incidents
1. **Stale Data Warning in UI (`data_freshness_seconds > 30`)**:
   - Check `demo-feeder` (demo mode) or `indexer` (live mode) logs: `docker compose logs -f demo-feeder risk-hot`.
   - Verify Redis stream lag: `redis-cli XINFO GROUPS stream:events`.
2. **Alerts Not Dispatching**:
   - Check `alerter` logs and `alert_deliveries` table for `status='dlq'`.
3. **Database Migrations**:
   - Run `alembic upgrade head` inside the `api` container.
