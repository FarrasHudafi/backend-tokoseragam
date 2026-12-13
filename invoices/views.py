from pathlib import Path

from django.http import HttpRequest, HttpResponse
from django.template.loader import render_to_string
from xhtml2pdf import pisa


def _money(value) -> str:
    try:
        s = f"{int(value):,}"  # en grouping, then convert to id grouping below
        return "Rp " + s.replace(",", ".")
    except (TypeError, ValueError):
        return "-"


# Brand constants — mirror src/lib/site.ts on the frontend.
SITE = {
    "name": "Seragam Buah Hati",
    "tagline": "Toko seragam sekolah",
    "phone": "082258690288",
    "address": "Jl. Raya Boulevard No. 45, Jakarta Timur",
}

# Logo wordmark (SVG) untuk header invoice. xhtml2pdf merender SVG lewat svglib;
# direferensikan sebagai file: URI absolut agar resolusinya tidak bergantung
# pada CWD proses server.
LOGO_URI = (
    Path(__file__).resolve().parent.parent / "static" / "images" / "logo-buah-hati.svg"
).as_uri()


def invoice_pdf(request: HttpRequest, code: str):
    # Local import to avoid a circular import with orders.urls at module load time.
    from orders.models import Order

    order = Order.objects.filter(code__iexact=code).first()
    user = request.user
    allowed = bool(order and user.is_authenticated and (order.user_id == user.id or user.is_admin()))
    # Anti-enumeration: unknown codes and codes belonging to someone else both
    # get the same 404 — a separate "Forbidden" would confirm the code exists.
    if not allowed:
        return HttpResponse("Not found", status=404)

    items = list(order.items.all())
    rows = [
        {
            "no": idx + 1,
            "name": it.name,
            "color": it.color or "-",
            "size": it.size or "-",
            "qty": it.qty,
            "unit": _money(it.unit_price),
            "line": _money(it.line_total),
        }
        for idx, it in enumerate(items)
    ]

    if order.ongkir is None:
        ongkir_str = "Menunggu konfirmasi"
    elif order.ongkir == 0:
        ongkir_str = "Gratis"
    else:
        ongkir_str = _money(order.ongkir)

    context = {
        "site": SITE,
        "logo_uri": LOGO_URI,
        "order": order,
        "rows": rows,
        "subtotal_str": _money(order.subtotal),
        "ongkir_str": ongkir_str,
        "ongkir_pending": order.ongkir is None,
        "total_str": _money(order.total),
        "paid_date": order.paid_at.strftime("%d %B %Y") if order.paid_at else "",
    }

    html = render_to_string("invoice.html", context)
    response = HttpResponse(content_type="application/pdf")
    result = pisa.CreatePDF(html, dest=response)  # xhtml2pdf renders the template to PDF bytes
    if result.err:
        return HttpResponse("Gagal membuat invoice.", status=500)
    response["Content-Disposition"] = f'inline; filename="invoice-{order.code}.pdf"'
    return response
