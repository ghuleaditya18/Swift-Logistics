import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import BaseMixin


class SampleOrder(BaseMixin, Base):
    __tablename__ = "sample_orders"

    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("customers.id"), index=True
    )

    customer_phone: Mapped[str] = mapped_column(String(16), index=True)

    number: Mapped[str] = mapped_column(String(100), unique=True)

    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    status: Mapped[str] = mapped_column(String(50), index=True)

    date: Mapped[date] = mapped_column(Date, index=True)
