from django.contrib import admin

from api.reviews.models import PerformanceReview, ReviewComment

admin.site.register(PerformanceReview)
admin.site.register(ReviewComment)
