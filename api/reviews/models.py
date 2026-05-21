from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext as _

from api.core.models import BaseModel, CharFieldSizes


class PerformanceReview(BaseModel):
    class Category(models.TextChoices):
        ATTENDANCE = "attendance", _("Attendance")
        PERFORMANCE = "performance", _("Performance")
        DISCIPLINE = "discipline", _("Discipline")
        TEAMWORK = "teamwork", _("Teamwork")
        GENERAL = "general", _("General")

    employment_record = models.ForeignKey(
        "employment.EmploymentRecord",
        on_delete=models.PROTECT,
        related_name="reviews",
    )
    employee = models.ForeignKey(
        "employees.EmployeeProfile",
        on_delete=models.PROTECT,
        related_name="reviews",
    )
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.PROTECT,
        related_name="reviews",
    )
    reviewer = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="submitted_reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    title = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    feedback_text = models.TextField()
    category = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=Category.choices,
        default=Category.GENERAL,
    )
    is_visible = models.BooleanField(default=True)

    class Meta:
        db_table = "performance_reviews"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.company} → {self.employee} | {self.rating}/5"


class ReviewComment(BaseModel):
    review = models.ForeignKey(
        PerformanceReview,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    employee = models.ForeignKey(
        "employees.EmployeeProfile",
        on_delete=models.CASCADE,
        related_name="review_comments",
    )
    comment = models.TextField()

    class Meta:
        db_table = "review_comments"
        ordering = ["created_at"]

    def __str__(self):
        return f"Comment by {self.employee} on review #{self.review_id}"
