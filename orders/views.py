import json
from datetime import datetime, timezone

from django.db import transaction
from django.http import HttpRequest, JsonResponse

from accounts.models import ShippingAddress

from .models import Order, OrderItem
from .pricing import catalog_price


def _json_body(request: HttpRequest) -> dict:
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return {}


def _as_int(value, default=0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _normalize_items(raw):
    """Build order items from the request payload.

    Product names and prices always come from the server-side catalogue
    (``pricing.CATALOG_PRICES``); whatever the client sends for those fields is
    ignored. Returns ``(items, error)`` where ``error`` describes the first
    invalid item so the caller can reject the whole order.
    """
    items = []
    for it in raw or []:
        if not isinstance(it, dict):
            return [], "Format item pesanan tidak valid."
        qty = _as_int(it.get("qty"), 1) or 1
        if qty > 1000:
            return [], "Maksimal 1.000 pcs per produk dalam satu pesanan."
        slug = str(it.get("slug") or it.get("product_slug") or "").strip()[:160]
        entry = catalog_price(slug) if slug else None
        if entry is None:
            return [], f"Produk tidak dikenal: {slug or '(tanpa slug)'}."
        name, price = entry
        items.append(
            {
                "product_slug": slug,
                "name": name,
                "color": str(it.get("color") or "").strip()[:80],
                "size": str(it.get("size") or "").strip()[:32],
                "qty": qty,
                "unit_price": price,
            }
        )
    return items, None


def _item_payload(item: OrderItem) -> dict:
    return {
        "id": item.id,
        "productSlug": item.product_slug,
        "name": item.name,
        "color": item.color,
        "size": item.size,
        "qty": item.qty,
        "unitPrice": item.unit_price,
        "lineTotal": item.line_total,
    }


def _order_payload(order: Order) -> dict:
    return {
        "id": order.id,
        "userId": order.user_id,
        "userEmail": order.user.email if order.user_id else "",
        "code": order.code,
        "status": order.status,
        "statusLabel": order.get_status_display(),
        "nama": order.nama,
        "telepon": order.telepon,
        "sekolah": order.sekolah,
        "alamat": order.alamat,
        "catatan": order.catatan,
        "subtotal": order.subtotal,
        "ongkir": order.ongkir,
        "total": order.total,
        "paidAt": order.paid_at.isoformat() if order.paid_at else None,
        "noteAdmin": order.note_admin,
        "createdAt": order.created_at.isoformat(),
        "updatedAt": order.updated_at.isoformat(),
        "items": [_item_payload(i) for i in order.items.all()],
    }


def _can_access(user, order: Order) -> bool:
    return user.is_authenticated and (order.user_id == user.id or user.is_admin())


# --------------------------------------------------------------------------- customer


def create_order(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Login diperlukan untuk memesan."}, status=401)

    data = _json_body(request)
    items, item_error = _normalize_items(data.get("items"))
    nama = str(data.get("nama") or "").strip()
    telepon = str(data.get("telepon") or "").strip()
    alamat = str(data.get("alamat") or "").strip()
    sekolah = str(data.get("sekolah") or "").strip()
    catatan = str(data.get("catatan") or "").strip()

    save_address = bool(data.get("saveAddress"))
    address_label = (str(data.get("addressLabel") or "").strip() or "Rumah")[:40]
    set_default_address = bool(data.get("setDefaultAddress"))

    if item_error:
        return JsonResponse({"error": item_error}, status=400)
    if not items:
        return JsonResponse({"error": "Keranjang kosong."}, status=400)
    if not (nama and telepon and alamat):
        return JsonResponse({"error": "Nama, No. HP dan alamat wajib diisi."}, status=400)

    # Harga & nama produk selalu dari katalog server; ongkir hanya bisa diset
    # oleh admin saat konfirmasi (lihat admin_update), bukan dari klien.
    subtotal = sum(i["qty"] * i["unit_price"] for i in items)
    ongkir = None
    total = subtotal

    with transaction.atomic():
        order = Order.objects.create(
            user=request.user, nama=nama, telepon=telepon, sekolah=sekolah,
            alamat=alamat, catatan=catatan, subtotal=subtotal, ongkir=ongkir, total=total,
            status=Order.Status.PENDING,
        )
        for i in items:
            OrderItem.objects.create(order=order, **i)

        if save_address:
            existing_qs = ShippingAddress.objects.filter(user=request.user)
            duplicate = existing_qs.filter(
                nama=nama[:120],
                telepon=telepon[:32],
                sekolah=sekolah[:160],
                alamat=alamat,
            ).first()
            has_any = existing_qs.exists()
            want_default = set_default_address or not has_any

            if duplicate is not None:
                if want_default and not duplicate.is_default:
                    existing_qs.filter(is_default=True).exclude(id=duplicate.id).update(
                        is_default=False
                    )
                    duplicate.is_default = True
                duplicate.label = address_label
                duplicate.save(update_fields=["label", "is_default", "updated_at"])
            elif existing_qs.count() < 20:
                if want_default:
                    existing_qs.filter(is_default=True).update(is_default=False)
                ShippingAddress.objects.create(
                    user=request.user,
                    label=address_label,
                    nama=nama[:120],
                    telepon=telepon[:32],
                    sekolah=sekolah[:160],
                    alamat=alamat,
                    is_default=want_default,
                )

    return JsonResponse({"order": _order_payload(order)}, status=201)


def order_detail(request: HttpRequest, code: str):
    order = Order.objects.filter(code__iexact=code).first()
    # Anti-enumeration: a code that exists but belongs to someone else must look
    # identical to a code that does not exist (same status, same message).
    if not order or not _can_access(request.user, order):
        return JsonResponse({"error": "Pesanan tidak ditemukan."}, status=404)
    return JsonResponse({"order": _order_payload(order)})


def my_orders(request: HttpRequest):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Login diperlukan."}, status=401)
    qs = Order.objects.filter(user=request.user).prefetch_related("items").order_by("-created_at")
    return JsonResponse({"orders": [_order_payload(o) for o in qs]})


# --------------------------------------------------------------------------- admin


def _is_admin(request: HttpRequest) -> bool:
    return request.user.is_authenticated and request.user.is_admin()


def admin_list(request: HttpRequest):
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)

    qs = Order.objects.select_related("user").prefetch_related("items").order_by("-created_at")
    status = request.GET.get("status")
    from_date = request.GET.get("from")
    to_date = request.GET.get("to")
    if status:
        qs = qs.filter(status=status)
    if from_date:
        qs = qs.filter(created_at__date__gte=from_date)
    if to_date:
        qs = qs.filter(created_at__date__lte=to_date)

    orders = list(qs)
    return JsonResponse({"count": len(orders), "orders": [_order_payload(o) for o in orders]})


def admin_update(request: HttpRequest, order_id: int):
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)
    if request.method not in ("PATCH", "POST"):
        return JsonResponse({"error": "Method not allowed"}, status=405)

    order = Order.objects.filter(id=order_id).first()
    if not order:
        return JsonResponse({"error": "Pesanan tidak ditemukan."}, status=404)

    data = _json_body(request)

    if "ongkir" in data:
        raw = data.get("ongkir")
        if raw in (None, ""):
            order.ongkir = None
        else:
            try:
                val = int(raw)
            except (TypeError, ValueError):
                return JsonResponse({"error": "Nominal ongkir tidak valid."}, status=400)
            if val < 0:
                return JsonResponse({"error": "Nominal ongkir tidak boleh negatif."}, status=400)
            order.ongkir = val
        order.total = order.subtotal + (order.ongkir or 0)

    if "status" in data:
        new_status = str(data.get("status")).upper()
        valid = [s.value for s in Order.Status]
        if new_status not in valid:
            return JsonResponse({"error": f"Status tidak valid. Pilihan: {valid}"}, status=400)
        order.status = new_status
        # Marking as PAID is what makes the PDF a proof of payment.
        if new_status == Order.Status.PAID:
            if order.ongkir is None:
                order.ongkir = 0
                order.total = order.subtotal
            if not order.paid_at:
                order.paid_at = datetime.now(timezone.utc)

    if order.status == Order.Status.CONFIRMED and order.ongkir is None:
        return JsonResponse(
            {"error": "Ongkir wajib diisi (isi 0 jika gratis ongkir) sebelum mengonfirmasi pesanan."},
            status=400,
        )

    if "note_admin" in data:
        order.note_admin = str(data.get("note_admin"))

    order.save()
    return JsonResponse({"order": _order_payload(order)})
