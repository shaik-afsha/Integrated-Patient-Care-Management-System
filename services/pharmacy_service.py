"""Medicine catalog: categories, CRUD, stock control, photo storage.

Admin gets full Create/Read/Update/Delete + stock adjustment + photo
upload/removal. Doctor and Patient only ever call the read-only functions
(list_medicines / get_medicine) — there is no UI path for them to reach the
write functions below, and every write function here is only ever imported
from views/admin_portal.py.

Photos are stored as downscaled bytes *in the database* (photo_data / photo_mime)
so the app works the same whether it's running locally or deployed somewhere
with an ephemeral filesystem. Pillow is imported lazily — if it isn't
installed, uploads are simply skipped and the medicine still saves fine with
a themed placeholder illustration (see views/medicine_art.py).
"""
from core.database import session_scope
from models.models import Medicine, MedicineCategory

FORM_CHOICES = ["tablet", "capsule", "syrup", "cream", "injection", "drops", "inhaler", "other"]

_MAX_PHOTO_DIM = 480  # longest side, px — plenty for catalog cards, keeps DB rows small


# ---------------------------------------------------------------- categories
def list_categories():
    with session_scope() as s:
        return [c.name for c in s.query(MedicineCategory).order_by(MedicineCategory.name)]


def add_category(name):
    with session_scope() as s:
        if s.query(MedicineCategory).filter(MedicineCategory.name == name).first():
            return False, "Category already exists."
        s.add(MedicineCategory(name=name))
    return True, "Category added."


def _get_or_create_category(s, name):
    name = (name or "General").strip() or "General"
    cat = s.query(MedicineCategory).filter(MedicineCategory.name == name).first()
    if not cat:
        cat = MedicineCategory(name=name)
        s.add(cat)
        s.flush()
    return cat


# ----------------------------------------------------------------- reading
def _to_dict(m: Medicine) -> dict:
    return {
        "id": m.id,
        "name": m.name,
        "category": m.category.name if m.category else "Uncategorized",
        "description": m.description,
        "strength": m.strength or "",
        "form": m.form or "tablet",
        "price": float(m.price or 0),
        "stock_qty": m.stock_qty or 0,
        "photo_url": m.photo_url,
        "has_photo": bool(m.photo_data),
    }


def list_medicines(category=None, search=None):
    with session_scope() as s:
        q = s.query(Medicine).join(MedicineCategory, isouter=True)
        if category and category != "All":
            q = q.filter(MedicineCategory.name == category)
        if search:
            like = f"%{search.strip()}%"
            q = q.filter(Medicine.name.ilike(like))
        rows = q.order_by(Medicine.name).all()
        return [_to_dict(m) for m in rows]


def get_medicine(medicine_id):
    with session_scope() as s:
        m = s.query(Medicine).get(medicine_id)
        return _to_dict(m) if m else None


def medicine_photo_bytes(medicine_id):
    """Returns (bytes, mime) or (None, None). Kept separate from get_medicine()
    so listing many medicines doesn't drag every photo blob along with it."""
    with session_scope() as s:
        m = s.query(Medicine).get(medicine_id)
        if not m or not m.photo_data:
            return None, None
        return m.photo_data, m.photo_mime or "image/png"


# ----------------------------------------------------------------- writing (admin only)
def add_medicine(name, category_name, description, price, stock_qty,
                  strength="", form="tablet", photo_bytes=None, photo_mime=None):
    if not name or not name.strip():
        return False, "Medicine name is required."
    with session_scope() as s:
        if s.query(Medicine).filter(Medicine.name.ilike(name.strip())).first():
            return False, "A medicine with that name already exists."
        cat = _get_or_create_category(s, category_name)
        data, mime = _downscale(photo_bytes, photo_mime) if photo_bytes else (None, None)
        s.add(Medicine(
            name=name.strip(), category_id=cat.id, description=description,
            strength=strength, form=form or "tablet",
            price=price, stock_qty=stock_qty,
            photo_data=data, photo_mime=mime,
        ))
    return True, "Medicine added to catalog."


def update_medicine(medicine_id, name=None, category_name=None, description=None,
                     price=None, strength=None, form=None):
    with session_scope() as s:
        m = s.query(Medicine).get(medicine_id)
        if not m:
            return False, "Medicine not found."
        if name:
            m.name = name.strip()
        if category_name:
            m.category = _get_or_create_category(s, category_name)
        if description is not None:
            m.description = description
        if price is not None:
            m.price = price
        if strength is not None:
            m.strength = strength
        if form:
            m.form = form
    return True, "Medicine updated."


def delete_medicine(medicine_id):
    with session_scope() as s:
        m = s.query(Medicine).get(medicine_id)
        if not m:
            return False, "Medicine not found."
        s.delete(m)
    return True, "Medicine deleted."


def update_stock(medicine_id, new_qty):
    with session_scope() as s:
        m = s.query(Medicine).get(medicine_id)
        if not m:
            return False, "Medicine not found."
        m.stock_qty = max(0, int(new_qty))
    return True, "Stock updated."


def adjust_stock(medicine_id, delta):
    """+delta to increase, -delta to decrease. Never goes below zero."""
    with session_scope() as s:
        m = s.query(Medicine).get(medicine_id)
        if not m:
            return False, "Medicine not found."
        m.stock_qty = max(0, (m.stock_qty or 0) + int(delta))
        return True, m.stock_qty


def set_photo(medicine_id, photo_bytes, photo_mime):
    data, mime = _downscale(photo_bytes, photo_mime)
    with session_scope() as s:
        m = s.query(Medicine).get(medicine_id)
        if not m:
            return False, "Medicine not found."
        m.photo_data = data
        m.photo_mime = mime
    return True, "Photo saved."


def remove_photo(medicine_id):
    with session_scope() as s:
        m = s.query(Medicine).get(medicine_id)
        if not m:
            return False, "Medicine not found."
        m.photo_data = None
        m.photo_mime = None
    return True, "Photo removed."


def low_stock_count(threshold=10):
    with session_scope() as s:
        return s.query(Medicine).filter(Medicine.stock_qty <= threshold).count()


# ----------------------------------------------------------------- image helper
def _downscale(photo_bytes, photo_mime):
    """Shrinks an uploaded image to a sane catalog-card size and re-encodes as
    PNG so every stored photo is a predictable, small, web-safe format —
    regardless of what the admin originally uploaded (jpg/webp/bmp/tiff/...).
    Falls back to storing the original bytes untouched if Pillow isn't
    installed, so uploads never hard-fail just because an optional dependency
    is missing."""
    try:
        from io import BytesIO

        from PIL import Image
        img = Image.open(BytesIO(photo_bytes))
        has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
        img = img.convert("RGBA") if has_alpha else img.convert("RGB")
        img.thumbnail((_MAX_PHOTO_DIM, _MAX_PHOTO_DIM))
        out = BytesIO()
        fmt = "PNG" if img.mode == "RGBA" else "JPEG"
        if fmt == "JPEG":
            img.save(out, format=fmt, quality=85, optimize=True)
        else:
            img.save(out, format=fmt, optimize=True)
        return out.getvalue(), f"image/{fmt.lower()}"
    except Exception:
        return photo_bytes, photo_mime or "image/png"
