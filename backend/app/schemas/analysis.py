from pydantic import BaseModel
from typing import Optional, List, Any
from datetime import datetime, date
from app.schemas.transaction import TransactionResponse

class PeriodAnalysisRequest(BaseModel):
    period: str  # 'monthly', 'quarterly', 'yearly'
    year: int
    month: Optional[int] = None
    quarter: Optional[int] = None
    account_id: Optional[str] = None
    category_id: Optional[str] = None

class SpendingTrend(BaseModel):
    period_label: str
    income: float
    expenses: float
    net: float
    transaction_count: int

class CategoryBreakdown(BaseModel):
    # Transactions may be uncategorized (category_id IS NULL), which the
    # transaction create API allows. Declaring this as a required str made
    # the dashboard and period-analysis endpoints fail with a 500.
    category_id: Optional[str] = None
    category_name: str
    category_icon: Optional[str] = None
    category_color: Optional[str] = None
    amount: float
    percentage: float
    transaction_count: int

class PeriodAnalysisResponse(BaseModel):
    period: str
    label: str
    total_income: float
    total_expenses: float
    net_savings: float
    savings_rate: float
    transaction_count: int
    category_breakdown: List[CategoryBreakdown]
    trends: List[SpendingTrend]
    top_merchants: List[dict]
    insights: List[str]

class PeriodBar(BaseModel):
    start: date
    money_in: float
    money_out: float

class CategoryChange(BaseModel):
    category_id: Optional[str] = None
    name: str
    icon: Optional[str] = None
    color: Optional[str] = None
    amount: float
    last_total: float  # all of the period before
    last_by_now: float  # the period before, up to the same day

class TopMerchant(BaseModel):
    merchant: str
    icon: Optional[str] = None
    color: Optional[str] = None
    total: float
    count: int

class PriceRise(BaseModel):
    name: str
    icon: Optional[str] = None
    color: Optional[str] = None
    amount: float
    before: float
    date: date

class NewCharge(BaseModel):
    name: str
    icon: Optional[str] = None
    color: Optional[str] = None
    amount: float
    since: date

class ClimbingCategory(BaseModel):
    category_id: str
    name: str
    icon: Optional[str] = None
    color: Optional[str] = None
    first_month: date
    first_amount: float
    last_month: date
    last_amount: float

class SpendingPatternsResponse(BaseModel):
    price_rises: List[PriceRise]
    new_charges: List[NewCharge]
    climbing: List[ClimbingCategory]

class InsightsResponse(BaseModel):
    currency: str
    other_currencies: List[str]
    period: str
    start: date
    end: date
    is_current: bool
    last_start: date
    bars: List[PeriodBar]
    categories: List[CategoryChange]
    merchants: List[TopMerchant]
    patterns: SpendingPatternsResponse

class ComparisonRequest(BaseModel):
    period1: str
    period2: str

class ComparisonResponse(BaseModel):
    income_change: float
    expense_change: float
    savings_change: float
    top_changes: List[dict]
    insights: List[str]

class DashboardSummary(BaseModel):
    currency: str
    other_currencies: List[str]
    total_balance: float
    monthly_income: float
    monthly_expenses: float
    net_worth_change: float
    budget_health: List[dict]
    recent_transactions: List[Any]
    upcoming_bills: List[Any]
    # get_dashboard() returns these three (analysis_service.py). They were
    # absent here, so FastAPI's response_model silently stripped them from
    # every dashboard response and DashboardPage crashed on
    # `data.spending_by_category.map(...)`. Declaring them restores the
    # payload the frontend already depends on.
    alerts: List[Any]
    goal_progress: List[Any]
    spending_by_category: List[CategoryBreakdown]

class CashflowLowestPoint(BaseModel):
    balance: float
    label: Optional[str] = None
    in_days: int = 0

class CashflowBucket(BaseModel):
    label: str
    start_date: str
    end_date: str
    inflow: float
    outflow: float
    net: float
    closing_balance: float

class CashflowProjectionResponse(BaseModel):
    generated_at: str
    start_date: str
    end_date: str
    days: int
    granularity: str
    currency: str
    opening_balance: float
    liabilities: float
    projected_closing_balance: float
    total_inflow: float
    total_outflow: float
    lowest_point: CashflowLowestPoint
    is_overdrawn: bool
    buckets: List[CashflowBucket]


class HomeCard(BaseModel):
    account_id: str
    name: str
    amount: float
    due_date: date

class HomeBill(BaseModel):
    id: str
    name: str
    amount: float
    due_date: date

class HomeBudget(BaseModel):
    id: str
    name: str
    icon: Optional[str] = None
    color: Optional[str] = None
    limit: float
    left: float
    percentage: float

class HomeReview(BaseModel):
    bills: List[HomeBill]
    cards: List[HomeCard]
    budgets: List[HomeBudget]
    uncategorized: int

class HomeBalance(BaseModel):
    date: date
    balance: float

class HomeCovered(BaseModel):
    account_names: List[str]
    balance_now: float
    until: date
    lowest: HomeBalance
    has_plans: bool
    points: List[HomeBalance]

class HomeCategory(BaseModel):
    name: str
    color: Optional[str] = None
    amount: float

class HomeSpending(BaseModel):
    total: float
    last_month_by_now: float
    categories: List[HomeCategory]

class HomeMonth(BaseModel):
    month: date
    total: float

class HomeNextMonth(BaseModel):
    month: date
    planned: float

class HomeUpcoming(BaseModel):
    date: date
    name: str
    amount: float
    kind: str

class HomeResponse(BaseModel):
    currency: str
    other_currencies: List[str]
    covered: Optional[HomeCovered] = None
    review: HomeReview
    spending: HomeSpending
    months: List[HomeMonth]
    next_month: HomeNextMonth
    budgets: List[HomeBudget]
    upcoming: List[HomeUpcoming]
    recent: List[TransactionResponse]

class UpcomingItem(BaseModel):
    date: date
    name: str
    amount: float  # negative takes money out
    kind: str  # income, expense, transfer, bill or card
    balance: Optional[float] = None  # what is left after it
    currency: Optional[str] = None
    # Where it comes from; one of these is set.
    bill_id: Optional[str] = None
    recurring_id: Optional[str] = None
    transaction_id: Optional[str] = None
    card_id: Optional[str] = None
    account_name: Optional[str] = None
    to_account_id: Optional[str] = None
    to_account_name: Optional[str] = None
    frequency: Optional[str] = None
    interval_value: Optional[int] = None
    pays_amount_due: bool = False

class UpcomingResponse(BaseModel):
    currency: str
    other_currencies: List[str]
    account_names: List[str]
    until: date
    balance_now: Optional[float] = None
    lowest: Optional[HomeBalance] = None
    points: List[HomeBalance]
    coming_in: float
    going_out: float
    items: List[UpcomingItem]

class MonthSummary(BaseModel):
    currency: str
    other_currencies: List[str]
    money_in: float
    money_out: float
    kept: float
    to_review: int
