from fastapi import FastAPI
from sqlalchemy import select

app = FastAPI()


@app.get("/products")
def all_products(session):
    # ruleid: list-endpoint-without-limit
    return list(session.scalars(select(Product).where(Product.event_id.is_(None)).order_by(Product.id)))


@app.get("/users")
def all_users(session):
    # ruleid: list-endpoint-without-limit
    return session.execute(select(User).order_by(User.id)).all()


@app.get("/events")
def events(session, limit: int = 20, offset: int = 0):
    # ok: list-endpoint-without-limit
    return list(session.scalars(select(Event).order_by(Event.id).limit(limit).offset(offset)))


@app.get("/merch")
def merch(session, limit: int = 50):
    # ok: list-endpoint-without-limit
    return list(session.scalars(select(Product).where(Product.id > 0).order_by(Product.id).limit(limit + 1)))


@app.post("/admin/export")
def export(session):
    # ok: list-endpoint-without-limit
    return list(session.scalars(select(Product)))
