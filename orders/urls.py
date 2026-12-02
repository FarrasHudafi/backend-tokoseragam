from django.urls import path

from . import views

# Invoice PDF view lives in the `invoices` app but is routed under /api/orders/.
from invoices.views import invoice_pdf

urlpatterns = [
    path("", views.create_order, name="order_create"),              # POST create order
    path("me", views.my_orders, name="my_orders"),                  # GET  my orders (login)
    path("admin/", views.admin_list, name="admin_orders"),          # GET  all orders (admin)
    path("admin/<int:order_id>/", views.admin_update, name="admin_order_update"),  # PATCH (admin)
    path("<str:code>/invoice.pdf", invoice_pdf, name="order_invoice"),             # GET PDF
    path("<str:code>", views.order_detail, name="order_detail"),     # GET detail by code (catch-all last)
]
