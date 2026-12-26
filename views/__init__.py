from datetime import timezone
from zoneinfo import ZoneInfo
from flask import g
from sqlalchemy import func, select
from models import db, Company, Notification, levels, required_levels, today
from services.booking import when
from views import admin, auth, company, portal, shared, student
from views.common import metrics as metrics, stages


def register(app):
    from views import flow
    from services.workflow import options, role
    from models import Evaluation, BlockList
    from services.booking import aware
    from models import now

    app.jinja_env.globals.update(
        future=lambda s: aware(s.startsAt) > now(),
        options=options,
        team_role=role,
        evaluation=lambda s: Evaluation.query.filter_by(
            application_id=s.applicationId, round_id=s.roundId
        ).first(),
        blocked=lambda r: r.strikes >= 3 or BlockList.query.filter_by(value=r.value, scope=r.scope).first(),
    )
    for module in (flow, auth, shared, student, company, admin, portal):
        app.register_blueprint(module.bp)
    app.jinja_env.globals.update(today=today, stages=stages, levels=levels, required_levels=required_levels)
    app.jinja_env.filters["ist"] = when

    @app.template_filter("india_date")
    def indiaDate(value):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(ZoneInfo("Asia/Kolkata")).date()

    @app.context_processor
    def workspace():
        if not getattr(g, "user", None):
            return {}
        unread = db.session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.userId == g.user.id, Notification.read.is_(False))
        )
        extra = {"unread": unread}
        if g.user.role == "company":
            extra["employer"] = db.session.get(Company, g.user.id)
        return extra
