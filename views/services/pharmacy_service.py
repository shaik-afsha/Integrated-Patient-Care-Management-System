"""Medicine catalog: categories, stock, pricing."""
from core.database import session_scope
from models.models import Medicine, MedicineCategory


def list_categories():
    with session_scope() as s:
        return [c.name for c in s.query(MedicineCategory).order_by(MedicineCategory.name)]


def add_category(name):
    with session_scope() as s:
        if s.query(MedicineCategory).filter(MedicineCategory.name == name).first():
            return False, "Category already exists."
        s.add(MedicineCategory(name=name))
    return True, "Category added."


def list_medicines(category=None):
    with session_scope() as s:
        q = s.query(Medicine).join(MedicineCategory, isouter=True)
        if category and category != "All":
            q = q.filter(MedicineCategory.name == category)
        rows = q.order_by(Medicine.name).all()
        return [
            {
                "id": m.id,
                "name": m.name,
                "category": m.category.name if m.category else "Uncategorized",
                "description": m.description,
                "price": float(m.price or 0),
                "stock_qty": m.stock_qty,
                "photo_url": m.photo_url,
            }
            for m in rows
        ]


def add_medicine(name, category_name, description, price, stock_qty, photo_url=None):
    with session_scope() as s:
        cat = s.query(MedicineCategory).filter(MedicineCategory.name == category_name).first()
        if not cat:
            cat = MedicineCategory(name=category_name)
            s.add(cat)
            s.flush()
        s.add(Medicine(
            name=name, category_id=cat.id, description=description,
            price=price, stock_qty=stock_qty, photo_url=photo_url,
        ))
    return True, "Medicine added to catalog."


def update_stock(medicine_id, new_qty):
    with session_scope() as s:
        m = s.query(Medicine).get(medicine_id)
        if not m:
            return False, "Medicine not found."
        m.stock_qty = new_qty
    return True, "Stock updated."


def low_stock_count(threshold=10):
    with session_scope() as s:
        return s.query(Medicine).filter(Medicine.stock_qty <= threshold).count()
