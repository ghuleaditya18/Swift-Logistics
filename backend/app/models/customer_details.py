import uuid

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import BaseMixin


class Address(BaseMixin, Base):
    __tablename__ = "addresses"

    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id"), index=True
    )

    address_line_1: Mapped[str] = mapped_column(String(255))
    address_line_2: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    country: Mapped[str] = mapped_column(String(100), default="India")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)


class Tag(BaseMixin, Base):
    __tablename__ = "tags"

    name: Mapped[str] = mapped_column(String(100), unique=True)


class CustomerTag(BaseMixin, Base):
    __tablename__ = "customer_tags"

    __table_args__ = (
        UniqueConstraint(
            "customer_id",
            "tag_id",
            name="uq_customer_tag",
        ),
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id"), index=True
    )

    tag_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tags.id"), index=True)
