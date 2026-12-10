from django.urls import path

from apps.contact.views import ContactMessageCreateView

urlpatterns = [
    path('contact-messages/', ContactMessageCreateView.as_view(), name='contact-message-create'),
]
