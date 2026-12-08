from django.urls import path

from apps.risk.views import RiskCalculateView

urlpatterns = [
    path("risk/calculate/", RiskCalculateView.as_view(), name="risk-calculate"),
]
