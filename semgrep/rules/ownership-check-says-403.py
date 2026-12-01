from fastapi import HTTPException


def get_order(row, user):
    if row["user_id"] != user["id"]:
        # ruleid: ownership-check-says-403
        raise HTTPException(status_code=403, detail="Not your order")
    return row


def get_basket(basket, user):
    if basket.user_id != user.id:
        # ruleid: ownership-check-says-403
        raise HTTPException(403, "Forbidden")
    return basket


def get_order_fixed(row, user):
    if row["user_id"] != user["id"]:
        # ok: ownership-check-says-403
        raise HTTPException(status_code=404, detail="Order not found")
    return row


def admin_only(user):
    if not user.is_admin:
        # ok: ownership-check-says-403
        raise HTTPException(403, "Admins only")
