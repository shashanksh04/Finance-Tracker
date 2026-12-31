from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.analysis import PeriodAnalysisResponse, DashboardSummary, CashflowProjectionResponse, HomeResponse, InsightsResponse, MonthSummary, UpcomingItem, UpcomingResponse
from app.services.analysis_service import AnalysisService
from app.services.budget_advisor_service import BudgetAdvisorService
from app.services.home_service import HomeService
from app.services.insights_service import InsightsService
from app.services.upcoming_service import UpcomingService
from datetime import date, timedelta
from typing import Optional, List, Dict, Any

router = APIRouter(prefix="/api/analysis", tags=["Analysis"])


@router.get("/dashboard", response_model=DashboardSummary)
async def get_dashboard(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = AnalysisService(db)
    return await service.get_dashboard_summary(user.id, (user.settings or {}).get("currency"))


@router.get("/home", response_model=HomeResponse)
async def get_home(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await HomeService(db).get_home(user.id, (user.settings or {}).get("currency"))


@router.get("/month-summary", response_model=MonthSummary)
async def get_month_summary(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await HomeService(db).month_summary(user.id, (user.settings or {}).get("currency"))


@router.get("/upcoming", response_model=UpcomingResponse)
async def get_upcoming(
    days: int = Query(30, ge=7, le=366),
    account_id: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await UpcomingService(db).get_upcoming(user.id, (user.settings or {}).get("currency"), days, account_id)


@router.get("/planned", response_model=List[UpcomingItem])
async def get_planned(start: date, end: date, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if not timedelta(0) <= end - start <= timedelta(days=62):
        raise HTTPException(status_code=422, detail="Ask for up to two months at a time")
    if end > date.today() + timedelta(days=366 * 5):
        return []
    return await UpcomingService(db).get_planned(user.id, start, end)


@router.get("/insights", response_model=InsightsResponse)
async def get_insights(
    period: str = Query("monthly", pattern="^(monthly|quarterly|yearly)$"),
    day: Optional[date] = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    day = max(day or date.today(), date(1970, 1, 1))
    return await InsightsService(db).get_insights(user.id, (user.settings or {}).get("currency"), period, day)


@router.get("/period", response_model=PeriodAnalysisResponse)
async def get_period_analysis(
    period: str = Query("monthly"),
    year: int = Query(None),
    month: Optional[int] = Query(None),
    quarter: Optional[int] = Query(None),
    account_id: Optional[str] = Query(None),
    category_id: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    import datetime
    if year is None:
        year = datetime.date.today().year
    currency = (user.settings or {}).get("currency")
    service = AnalysisService(db)
    return await service.get_period_analysis(user.id, period, year, month, quarter, account_id, category_id, currency)


@router.get("/net-worth-trend")
async def get_net_worth_trend(
    months: int = Query(12, ge=1, le=120),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = AnalysisService(db)
    return await service.get_net_worth_trend(user.id, months, (user.settings or {}).get("currency"))


@router.get("/calendar")
async def get_calendar(
    year: int = Query(...),
    month: int = Query(..., ge=1, le=12),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = AnalysisService(db)
    return await service.get_calendar(user.id, year, month)


@router.get("/budget-advisor", response_model=List[Dict[str, Any]])
async def get_budget_advice(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = BudgetAdvisorService(db)
    return await service.get_recommendations(user.id)

@router.get("/cashflow", response_model=CashflowProjectionResponse)
async def get_cashflow(
    days: int = Query(90, ge=7, le=365),
    account_id: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = AnalysisService(db)
    return await service.get_cashflow_projection(
        user_id=user.id,
        days=days,
        account_id=account_id,
        currency=(user.settings or {}).get("currency", "USD"),
    )
