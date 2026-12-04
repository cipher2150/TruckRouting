from django.urls import path

from planner import views

urlpatterns = [
    path("api/geocode", views.geocode),
    path("api/plan", views.plan),
]
