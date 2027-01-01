from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import NotificationViewSet
from .whatsapp_settings import WhatsAppSettingsView, WhatsAppTestView

router = DefaultRouter()
router.register(r"notifications", NotificationViewSet, basename="notification")

urlpatterns = [
    path("whatsapp-settings/", WhatsAppSettingsView.as_view()),
    path("whatsapp-settings/test/", WhatsAppTestView.as_view()),
    path("", include(router.urls)),
]
