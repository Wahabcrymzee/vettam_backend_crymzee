from django.http import JsonResponse
from rest_framework import status

from api.google_recaptcha.models import Recaptcha



class PlatformMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if self.check_view(request):
            platform = request.headers.get("platform", "ios")
            if not platform:
                return JsonResponse({"platform": "Key missing in headers !"}, status=status.HTTP_400_BAD_REQUEST)
            if platform not in dict(Recaptcha.Platform.choices).keys():
                return JsonResponse({"platform": "Incorrect platform key in headers !"}, status=status.HTTP_400_BAD_REQUEST)
            response = self.get_response(request)
            return response
        else:
            response = self.get_response(request)
            return response

    def check_view(self, request):
        specific_views = ["/api/auth/seller-login/", "/api/auth/buyer-login/", "/api/otp/change-mobile", "/api/otp/send"]
        return request.path in specific_views
