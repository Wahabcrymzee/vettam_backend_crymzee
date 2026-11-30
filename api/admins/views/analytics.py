from datetime import timedelta

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncDay, TruncMonth, TruncWeek
from django.utils import timezone
from rest_framework.decorators import action

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.utils import DotsValidationError
from api.admins.permissions import IsAdminOrSuperAdmin
from api.companies.models import Company
from api.disputes.models import Dispute
from api.employees.models import EmployeeProfile
from api.employment.models import EmploymentRecord
from api.reviews.models import PerformanceReview
from api.subscriptions.models import CompanySubscription, PaymentTransaction, SubscriptionPlan


RANGE_DAYS = {
    "7days": 7,
    "30days": 30,
    "90days": 90,
    "1year": 365,
}

PLAN_TYPE_ORDER = [
    SubscriptionPlan.PlanType.BASIC,
    SubscriptionPlan.PlanType.PROFESSIONAL,
    SubscriptionPlan.PlanType.ENTERPRISE,
]

BILLING_INTERVAL_KEYS = [
    SubscriptionPlan.BillingInterval.MONTHLY,
    SubscriptionPlan.BillingInterval.SEMI_ANNUAL,
    SubscriptionPlan.BillingInterval.ANNUAL,
]


def get_subscription_breakdown_by_plan(active_only=True):
    """
    Return active subscription counts grouped by plan type and billing interval.

    Example:
        {
            "basic": {"total": 5, "monthly": 2, "semi_annual": 1, "annual": 2},
            "professional": {...},
            "enterprise": {...},
            "total": 12,
        }
    """
    queryset = CompanySubscription.objects.filter(plan__isnull=False)
    if active_only:
        queryset = queryset.filter(
            status=CompanySubscription.SubscriptionStatus.ACTIVE
        )

    counts = (
        queryset
        .filter(plan__plan_type__in=PLAN_TYPE_ORDER)
        .values("plan__plan_type", "plan__billing_interval")
        .annotate(count=Count("id"))
    )

    breakdown = {
        plan_type: {
            "total": 0,
            SubscriptionPlan.BillingInterval.MONTHLY: 0,
            SubscriptionPlan.BillingInterval.SEMI_ANNUAL: 0,
            SubscriptionPlan.BillingInterval.ANNUAL: 0,
        }
        for plan_type in PLAN_TYPE_ORDER
    }

    for row in counts:
        plan_type = row["plan__plan_type"]
        billing_interval = row["plan__billing_interval"]
        if plan_type not in breakdown:
            continue
        if billing_interval in breakdown[plan_type]:
            breakdown[plan_type][billing_interval] = row["count"]
            breakdown[plan_type]["total"] += row["count"]

    return {
        **breakdown,
        "total": sum(item["total"] for item in breakdown.values()),
    }


class AdminAnalyticsViewSet(GenericDotsViewSet):
    """
    Analytics endpoints for the admin portal.

    All endpoints accept:
        ?range=7days | 30days | 90days | 1year   (default: 30days)

    Endpoints:
        GET /admin/analytics/overview/
        GET /admin/analytics/companies/
        GET /admin/analytics/staff/
        GET /admin/analytics/disputes/
        GET /admin/analytics/revenue/
        GET /admin/analytics/subscriptions/
    """

    permission_classes = [IsAdminOrSuperAdmin]

    # ------------------------------------------------------------------ #
    # Helpers                                                              #
    # ------------------------------------------------------------------ #

    def _parse_range(self, request):
        """Return (range_label, now, period_start, prev_period_start)."""
        range_param = request.query_params.get("range", "30days")
        if range_param not in RANGE_DAYS:
            raise DotsValidationError(
                {"range": ["Invalid range. Accepted values: 7days, 30days, 90days, 1year."]}
            )
        days = RANGE_DAYS[range_param]
        now = timezone.now()
        start = now - timedelta(days=days)
        prev_start = start - timedelta(days=days)
        return range_param, now, start, prev_start

    def _trend_data(self, queryset, date_field, range_param, start):
        """Return {labels, data} chart-friendly trend buckets."""
        if range_param in ("7days", "30days"):
            trunc_fn, fmt = TruncDay, "%b %d"
        elif range_param == "90days":
            trunc_fn, fmt = TruncWeek, "%b %d"
        else:
            trunc_fn, fmt = TruncMonth, "%b %Y"

        rows = (
            queryset
            .filter(**{f"{date_field}__gte": start})
            .annotate(period=trunc_fn(date_field))
            .values("period")
            .annotate(count=Count("id"))
            .order_by("period")
        )
        return {
            "labels": [r["period"].strftime(fmt) for r in rows],
            "data": [r["count"] for r in rows],
        }

    @staticmethod
    def _growth_pct(current, previous):
        if previous == 0:
            return 100.0 if current > 0 else 0.0
        return round(((current - previous) / previous) * 100, 1)

    # ------------------------------------------------------------------ #
    # Overview                                                             #
    # ------------------------------------------------------------------ #

    @action(detail=False, methods=["GET"])
    def overview(self, request):
        """High-level KPI snapshot across all modules."""
        range_param, now, start, prev_start = self._parse_range(request)

        # Companies
        total_companies = Company.objects.count()
        new_companies = Company.objects.filter(created_at__gte=start).count()
        prev_companies = Company.objects.filter(
            created_at__gte=prev_start, created_at__lt=start
        ).count()

        # Subscriptions
        total_subscriptions = CompanySubscription.objects.count()
        active_subscriptions = CompanySubscription.objects.filter(
            status=CompanySubscription.SubscriptionStatus.ACTIVE
        ).count()
        new_subscriptions = CompanySubscription.objects.filter(created_at__gte=start).count()
        prev_subscriptions = CompanySubscription.objects.filter(
            created_at__gte=prev_start, created_at__lt=start
        ).count()

        # Staff (employees)
        total_staff = EmployeeProfile.objects.exclude(user__account_status="deleted").count()
        new_staff = EmployeeProfile.objects.filter(created_at__gte=start).count()
        prev_staff = EmployeeProfile.objects.filter(
            created_at__gte=prev_start, created_at__lt=start
        ).count()
        active_staff = EmploymentRecord.objects.filter(
            status=EmploymentRecord.Status.ACTIVE
        ).values("employee").distinct().count()

        # Disputes
        total_disputes = Dispute.objects.count()
        open_disputes = Dispute.objects.filter(
            status__in=[Dispute.Status.OPEN, Dispute.Status.INVESTIGATING, Dispute.Status.URGENT]
        ).count()
        resolved_disputes = Dispute.objects.filter(status=Dispute.Status.RESOLVED).count()
        new_disputes = Dispute.objects.filter(created_at__gte=start).count()
        prev_disputes = Dispute.objects.filter(
            created_at__gte=prev_start, created_at__lt=start
        ).count()

        # Reviews
        avg_rating = PerformanceReview.objects.filter(
            is_visible=True
        ).aggregate(avg=Avg("rating"))["avg"]

        # Growth trend — combined chart (companies + staff + subscriptions per period)
        company_trend = self._trend_data(Company.objects, "created_at", range_param, start)
        staff_trend = self._trend_data(EmployeeProfile.objects, "created_at", range_param, start)
        subscription_trend = self._trend_data(CompanySubscription.objects, "created_at", range_param, start)
        subscription_breakdown = get_subscription_breakdown_by_plan(active_only=True)

        return helper.SuccessResponse({
            "range": range_param,
            "kpis": {
                "companies": {
                    "total": total_companies,
                    "new_in_range": new_companies,
                    "growth_pct": self._growth_pct(new_companies, prev_companies),
                },
                "subscriptions": {
                    "total": total_subscriptions,
                    "active": active_subscriptions,
                    "new_in_range": new_subscriptions,
                    "growth_pct": self._growth_pct(new_subscriptions, prev_subscriptions),
                    "by_plan_type": subscription_breakdown,
                },
                "staff": {
                    "total": total_staff,
                    "active": active_staff,
                    "new_in_range": new_staff,
                    "growth_pct": self._growth_pct(new_staff, prev_staff),
                },
                "disputes": {
                    "total": total_disputes,
                    "open": open_disputes,
                    "resolved": resolved_disputes,
                    "new_in_range": new_disputes,
                    "growth_pct": self._growth_pct(new_disputes, prev_disputes),
                },
                "reviews": {
                    "avg_rating": round(avg_rating, 2) if avg_rating else None,
                },
            },
            "charts": {
                "company_growth": company_trend,
                "subscription_growth": subscription_trend,
                "staff_growth": staff_trend,
            },
        })

    # ------------------------------------------------------------------ #
    # Companies                                                            #
    # ------------------------------------------------------------------ #

    @action(detail=False, methods=["GET"])
    def companies(self, request):
        """Company-specific analytics."""
        range_param, now, start, prev_start = self._parse_range(request)

        total = Company.objects.count()
        active = Company.objects.filter(is_active=True).count()
        inactive = total - active
        new_in_range = Company.objects.filter(created_at__gte=start).count()
        prev_in_range = Company.objects.filter(
            created_at__gte=prev_start, created_at__lt=start
        ).count()

        avg_staff = EmploymentRecord.objects.filter(
            status=EmploymentRecord.Status.ACTIVE
        ).values("company").annotate(n=Count("id")).aggregate(avg=Avg("n"))["avg"]

        # Top 5 companies by active staff
        top_companies = (
            Company.objects
            .annotate(
                staff_count=Count(
                    "employment_records",
                    filter=Q(employment_records__status=EmploymentRecord.Status.ACTIVE),
                )
            )
            .order_by("-staff_count")
            .values("id", "company_name", "is_active", "staff_count", "created_at")
            [:5]
        )

        growth_trend = self._trend_data(Company.objects, "created_at", range_param, start)
        subscription_breakdown = get_subscription_breakdown_by_plan(active_only=True)

        return helper.SuccessResponse({
            "range": range_param,
            "kpis": {
                "total": total,
                "active": active,
                "inactive": inactive,
                "new_in_range": new_in_range,
                "growth_pct": self._growth_pct(new_in_range, prev_in_range),
                "avg_staff_per_company": round(avg_staff, 1) if avg_staff else 0,
                "subscriptions_by_plan_type": subscription_breakdown,
            },
            "charts": {
                "growth_trend": growth_trend,
                "status_distribution": {
                    "labels": ["Active", "Inactive"],
                    "data": [active, inactive],
                },
                "top_companies_by_staff": {
                    "labels": [c["company_name"] for c in top_companies],
                    "data": [c["staff_count"] for c in top_companies],
                },
                "subscription_plan_distribution": {
                    "labels": ["Basic", "Professional", "Enterprise"],
                    "data": [
                        subscription_breakdown["basic"]["total"],
                        subscription_breakdown["professional"]["total"],
                        subscription_breakdown["enterprise"]["total"],
                    ],
                },
            },
            "top_companies": list(top_companies),
        })

    # ------------------------------------------------------------------ #
    # Staff                                                                #
    # ------------------------------------------------------------------ #

    @action(detail=False, methods=["GET"])
    def staff(self, request):
        """Staff / employee analytics."""
        range_param, now, start, prev_start = self._parse_range(request)

        total = EmployeeProfile.objects.exclude(user__account_status="deleted").count()
        active = EmploymentRecord.objects.filter(
            status=EmploymentRecord.Status.ACTIVE
        ).values("employee").distinct().count()
        new_in_range = EmployeeProfile.objects.filter(created_at__gte=start).count()
        prev_in_range = EmployeeProfile.objects.filter(
            created_at__gte=prev_start, created_at__lt=start
        ).count()

        avg_rating = PerformanceReview.objects.filter(
            is_visible=True
        ).aggregate(avg=Avg("rating"))["avg"]

        # Rating distribution (1–5)
        rating_counts = (
            PerformanceReview.objects
            .filter(is_visible=True)
            .values("rating")
            .annotate(count=Count("id"))
            .order_by("rating")
        )
        rating_map = {r["rating"]: r["count"] for r in rating_counts}
        rating_distribution = {
            "labels": ["1 Star", "2 Stars", "3 Stars", "4 Stars", "5 Stars"],
            "data": [rating_map.get(i, 0) for i in range(1, 6)],
        }

        # Top 5 rated staff
        top_rated = (
            EmployeeProfile.objects
            .annotate(
                avg_rating=Avg("reviews__rating", filter=Q(reviews__is_visible=True)),
                review_count=Count("reviews", filter=Q(reviews__is_visible=True)),
            )
            .filter(avg_rating__isnull=False)
            .order_by("-avg_rating")
            .values("id", "first_name", "last_name", "designation", "avg_rating", "review_count")
            [:5]
        )

        # Employment type distribution
        emp_type_counts = (
            EmploymentRecord.objects
            .filter(status=EmploymentRecord.Status.ACTIVE)
            .values("employment_type")
            .annotate(count=Count("id"))
        )
        emp_type_map = {r["employment_type"]: r["count"] for r in emp_type_counts}

        growth_trend = self._trend_data(EmployeeProfile.objects, "created_at", range_param, start)

        return helper.SuccessResponse({
            "range": range_param,
            "kpis": {
                "total": total,
                "active": active,
                "new_in_range": new_in_range,
                "growth_pct": self._growth_pct(new_in_range, prev_in_range),
                "avg_rating": round(avg_rating, 2) if avg_rating else None,
            },
            "charts": {
                "growth_trend": growth_trend,
                "rating_distribution": rating_distribution,
                "employment_type_distribution": {
                    "labels": ["Full Time", "Part Time", "Contract"],
                    "data": [
                        emp_type_map.get(EmploymentRecord.EmploymentType.FULL_TIME, 0),
                        emp_type_map.get(EmploymentRecord.EmploymentType.PART_TIME, 0),
                        emp_type_map.get(EmploymentRecord.EmploymentType.CONTRACT, 0),
                    ],
                },
            },
            "top_rated_staff": list(top_rated),
        })

    # ------------------------------------------------------------------ #
    # Disputes                                                             #
    # ------------------------------------------------------------------ #

    @action(detail=False, methods=["GET"])
    def disputes(self, request):
        """Dispute analytics."""
        range_param, now, start, prev_start = self._parse_range(request)

        total = Dispute.objects.count()
        open_count = Dispute.objects.filter(status=Dispute.Status.OPEN).count()
        investigating = Dispute.objects.filter(status=Dispute.Status.INVESTIGATING).count()
        urgent = Dispute.objects.filter(status=Dispute.Status.URGENT).count()
        resolved = Dispute.objects.filter(status=Dispute.Status.RESOLVED).count()
        rejected = Dispute.objects.filter(status=Dispute.Status.REJECTED).count()
        new_in_range = Dispute.objects.filter(created_at__gte=start).count()
        prev_in_range = Dispute.objects.filter(
            created_at__gte=prev_start, created_at__lt=start
        ).count()

        resolution_rate = round((resolved / total) * 100, 1) if total > 0 else 0.0

        # Average resolution time (resolved disputes only)
        avg_resolution_days = None
        resolved_with_time = Dispute.objects.filter(
            status=Dispute.Status.RESOLVED,
            resolved_at__isnull=False,
        ).annotate(
            resolution_time=ExpressionWrapper(
                F("resolved_at") - F("created_at"),
                output_field=DurationField(),
            )
        ).aggregate(avg=Avg("resolution_time"))
        if resolved_with_time["avg"]:
            avg_resolution_days = round(
                resolved_with_time["avg"].total_seconds() / 86400, 1
            )

        # Resolution trend chart
        resolution_trend = self._trend_data(
            Dispute.objects.filter(status=Dispute.Status.RESOLVED, resolved_at__isnull=False),
            "resolved_at",
            range_param,
            start,
        )

        # New disputes trend
        new_disputes_trend = self._trend_data(
            Dispute.objects, "created_at", range_param, start
        )

        # Dispute type distribution
        type_counts = (
            Dispute.objects
            .values("dispute_type")
            .annotate(count=Count("id"))
        )
        type_map = {r["dispute_type"]: r["count"] for r in type_counts}

        # Recent disputes
        recent = (
            Dispute.objects
            .select_related("employee", "company")
            .order_by("-created_at")
            .values(
                "id", "title", "status", "priority",
                "employee__first_name", "employee__last_name",
                "company__company_name", "created_at",
            )
            [:5]
        )

        return helper.SuccessResponse({
            "range": range_param,
            "kpis": {
                "total": total,
                "open": open_count,
                "investigating": investigating,
                "urgent": urgent,
                "resolved": resolved,
                "rejected": rejected,
                "new_in_range": new_in_range,
                "growth_pct": self._growth_pct(new_in_range, prev_in_range),
                "resolution_rate": resolution_rate,
                "avg_resolution_days": avg_resolution_days,
            },
            "charts": {
                "status_distribution": {
                    "labels": ["Open", "Investigating", "Urgent", "Resolved", "Rejected"],
                    "data": [open_count, investigating, urgent, resolved, rejected],
                },
                "dispute_type_distribution": {
                    "labels": ["Review", "Work History"],
                    "data": [
                        type_map.get(Dispute.DisputeType.REVIEW, 0),
                        type_map.get(Dispute.DisputeType.WORK_HISTORY, 0),
                    ],
                },
                "new_disputes_trend": new_disputes_trend,
                "resolution_trend": resolution_trend,
            },
            "recent_disputes": list(recent),
        })

    # ------------------------------------------------------------------ #
    # Subscriptions Analytics                                            #
    # ------------------------------------------------------------------ #

    @action(detail=False, methods=["GET"])
    def subscriptions(self, request):
        """
        Subscription and revenue analytics based on CompanySubscription and PaymentTransaction.
        """
        range_param, now, start, prev_start = self._parse_range(request)

        # Subscription counts
        total_subscriptions = CompanySubscription.objects.count()
        active_subscriptions = CompanySubscription.objects.filter(
            status=CompanySubscription.SubscriptionStatus.ACTIVE
        ).count()
        inactive_subscriptions = CompanySubscription.objects.filter(
            status=CompanySubscription.SubscriptionStatus.INACTIVE
        ).count()
        suspended_subscriptions = CompanySubscription.objects.filter(
            status=CompanySubscription.SubscriptionStatus.SUSPENDED
        ).count()
        cancelled_subscriptions = CompanySubscription.objects.filter(
            status=CompanySubscription.SubscriptionStatus.CANCELLED
        ).count()
        expired_subscriptions = CompanySubscription.objects.filter(
            status=CompanySubscription.SubscriptionStatus.EXPIRED
        ).count()
        attention_subscriptions = CompanySubscription.objects.filter(
            status=CompanySubscription.SubscriptionStatus.ATTENTION
        ).count()
        new_subscriptions = CompanySubscription.objects.filter(created_at__gte=start).count()
        prev_subscriptions = CompanySubscription.objects.filter(
            created_at__gte=prev_start, created_at__lt=start
        ).count()

        # Plan distribution
        plan_counts = (
            CompanySubscription.objects
            .values("plan__plan_type", "plan__name")
            .annotate(count=Count("id"))
            .order_by("-count")
        )
        plan_distribution = {
            "labels": [f"{p['plan__name']}" for p in plan_counts],
            "data": [p["count"] for p in plan_counts],
        }

        # Revenue metrics
        total_revenue = PaymentTransaction.objects.filter(
            status=PaymentTransaction.TransactionStatus.SUCCESS
        ).aggregate(total=Sum("amount"))["total"] or 0
        
        period_revenue = PaymentTransaction.objects.filter(
            status=PaymentTransaction.TransactionStatus.SUCCESS,
            created_at__gte=start
        ).aggregate(total=Sum("amount"))["total"] or 0
        
        prev_period_revenue = PaymentTransaction.objects.filter(
            status=PaymentTransaction.TransactionStatus.SUCCESS,
            created_at__gte=prev_start,
            created_at__lt=start
        ).aggregate(total=Sum("amount"))["total"] or 0

        # Transactions
        total_transactions = PaymentTransaction.objects.count()
        successful_transactions = PaymentTransaction.objects.filter(
            status=PaymentTransaction.TransactionStatus.SUCCESS
        ).count()
        failed_transactions = PaymentTransaction.objects.filter(
            status=PaymentTransaction.TransactionStatus.FAILED
        ).count()
        pending_transactions = PaymentTransaction.objects.filter(
            status=PaymentTransaction.TransactionStatus.PENDING
        ).count()

        # Revenue trend
        if range_param in ("7days", "30days"):
            trunc_fn, fmt = TruncDay, "%b %d"
        elif range_param == "90days":
            trunc_fn, fmt = TruncWeek, "%b %d"
        else:
            trunc_fn, fmt = TruncMonth, "%b %Y"

        revenue_trend_rows = (
            PaymentTransaction.objects
            .filter(status=PaymentTransaction.TransactionStatus.SUCCESS, created_at__gte=start)
            .annotate(period=trunc_fn("created_at"))
            .values("period")
            .annotate(total=Sum("amount"))
            .order_by("period")
        )
        revenue_trend = {
            "labels": [r["period"].strftime(fmt) for r in revenue_trend_rows],
            "data": [float(r["total"] or 0) for r in revenue_trend_rows],
        }

        # Subscription trend
        subscription_trend = self._trend_data(
            CompanySubscription.objects, "created_at", range_param, start
        )

        # Top companies by subscription value
        top_by_value = (
            CompanySubscription.objects
            .filter(status=CompanySubscription.SubscriptionStatus.ACTIVE)
            .select_related("company", "plan")
            .values("company__id", "company__company_name", "plan__price")
            .annotate(count=Count("id"))
            .order_by("-plan__price")
            [:5]
        )

        return helper.SuccessResponse({
            "range": range_param,
            "kpis": {
                "subscriptions": {
                    "total": total_subscriptions,
                    "active": active_subscriptions,
                    "inactive": inactive_subscriptions,
                    "suspended": suspended_subscriptions,
                    "cancelled": cancelled_subscriptions,
                    "expired": expired_subscriptions,
                    "attention": attention_subscriptions,
                    "new_in_range": new_subscriptions,
                    "growth_pct": self._growth_pct(new_subscriptions, prev_subscriptions),
                },
                "revenue": {
                    "total_lifetime": float(total_revenue),
                    "period_revenue": float(period_revenue),
                    "revenue_growth_pct": self._growth_pct(period_revenue, prev_period_revenue),
                    "avg_revenue_per_subscription": float(total_revenue / total_subscriptions) if total_subscriptions > 0 else 0,
                },
                "transactions": {
                    "total": total_transactions,
                    "successful": successful_transactions,
                    "failed": failed_transactions,
                    "pending": pending_transactions,
                    "success_rate": round((successful_transactions / total_transactions) * 100, 1) if total_transactions > 0 else 0,
                },
            },
            "charts": {
                "subscription_status_distribution": {
                    "labels": ["Active", "Inactive", "Suspended", "Cancelled", "Expired", "Attention"],
                    "data": [
                        active_subscriptions,
                        inactive_subscriptions,
                        suspended_subscriptions,
                        cancelled_subscriptions,
                        expired_subscriptions,
                        attention_subscriptions,
                    ],
                },
                "plan_distribution": plan_distribution,
                "revenue_trend": revenue_trend,
                "subscription_trend": subscription_trend,
                "transaction_status_distribution": {
                    "labels": ["Successful", "Failed", "Pending"],
                    "data": [successful_transactions, failed_transactions, pending_transactions],
                },
            },
            "top_companies_by_subscription": [
                {
                    "id": r["company__id"],
                    "company_name": r["company__company_name"],
                    "plan_price": float(r["plan__price"]),
                }
                for r in top_by_value
            ],
        })

    # ------------------------------------------------------------------ #
    # Revenue (payroll-based — subscription model now implemented)    #
    # ------------------------------------------------------------------ #

    @action(detail=False, methods=["GET"])
    def revenue(self, request):
        """
        Payroll / compensation insights derived from EmploymentRecord.salary.
        Also includes subscription revenue analytics.
        """
        range_param, now, start, prev_start = self._parse_range(request)

        active_records = EmploymentRecord.objects.filter(
            status=EmploymentRecord.Status.ACTIVE,
            salary__isnull=False,
        )
        prev_records = EmploymentRecord.objects.filter(
            status=EmploymentRecord.Status.ACTIVE,
            salary__isnull=False,
            created_at__lt=start,
        )

        totals = active_records.aggregate(
            total_payroll=Sum("salary"),
            avg_salary=Avg("salary"),
            records_with_salary=Count("id"),
        )
        prev_totals = prev_records.aggregate(total_payroll=Sum("salary"))

        total_payroll = float(totals["total_payroll"] or 0)
        avg_salary = float(totals["avg_salary"] or 0)
        prev_payroll = float(prev_totals["total_payroll"] or 0)

        # Top 5 companies by total payroll
        top_by_payroll = (
            EmploymentRecord.objects
            .filter(status=EmploymentRecord.Status.ACTIVE, salary__isnull=False)
            .values("company__id", "company__company_name")
            .annotate(total_payroll=Sum("salary"), headcount=Count("id"))
            .order_by("-total_payroll")
            [:5]
        )

        # Employment type payroll split
        type_payroll = (
            EmploymentRecord.objects
            .filter(status=EmploymentRecord.Status.ACTIVE, salary__isnull=False)
            .values("employment_type")
            .annotate(total=Sum("salary"))
        )
        type_map = {r["employment_type"]: float(r["total"] or 0) for r in type_payroll}

        # Payroll growth trend: sum of salaries of records created per bucket
        if range_param in ("7days", "30days"):
            trunc_fn, fmt = TruncDay, "%b %d"
        elif range_param == "90days":
            trunc_fn, fmt = TruncWeek, "%b %d"
        else:
            trunc_fn, fmt = TruncMonth, "%b %Y"

        payroll_trend_rows = (
            EmploymentRecord.objects
            .filter(status=EmploymentRecord.Status.ACTIVE, salary__isnull=False, created_at__gte=start)
            .annotate(period=trunc_fn("created_at"))
            .values("period")
            .annotate(total=Sum("salary"))
            .order_by("period")
        )
        payroll_trend = {
            "labels": [r["period"].strftime(fmt) for r in payroll_trend_rows],
            "data": [float(r["total"] or 0) for r in payroll_trend_rows],
        }

        # Subscription revenue
        subscription_revenue = PaymentTransaction.objects.filter(
            status=PaymentTransaction.TransactionStatus.SUCCESS
        ).aggregate(total=Sum("amount"))["total"] or 0

        return helper.SuccessResponse({
            "range": range_param,
            "revenue_model_available": True,
            "note": "Revenue data includes both employee payroll and subscription payments.",
            "kpis": {
                "payroll": {
                    "total_payroll": total_payroll,
                    "avg_salary": round(avg_salary, 2),
                    "records_with_salary": totals["records_with_salary"],
                    "payroll_growth_pct": self._growth_pct(total_payroll, prev_payroll),
                },
                "subscriptions": {
                    "total_subscription_revenue": float(subscription_revenue),
                    "total_revenue": total_payroll + float(subscription_revenue),
                },
            },
            "charts": {
                "payroll_trend": payroll_trend,
                "employment_type_payroll_split": {
                    "labels": ["Full Time", "Part Time", "Contract"],
                    "data": [
                        type_map.get(EmploymentRecord.EmploymentType.FULL_TIME, 0),
                        type_map.get(EmploymentRecord.EmploymentType.PART_TIME, 0),
                        type_map.get(EmploymentRecord.EmploymentType.CONTRACT, 0),
                    ],
                },
                "top_companies_by_payroll": {
                    "labels": [r["company__company_name"] for r in top_by_payroll],
                    "data": [float(r["total_payroll"]) for r in top_by_payroll],
                },
            },
            "top_companies_by_payroll": [
                {
                    "id": r["company__id"],
                    "company_name": r["company__company_name"],
                    "total_payroll": float(r["total_payroll"]),
                    "headcount": r["headcount"],
                }
                for r in top_by_payroll
            ],
        })
