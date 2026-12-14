import enum
import uuid
from decimal import Decimal

from sqlalchemy import Enum, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import BaseMixin
from app.models.customer import CustomerSource


class LeadStage(str, enum.Enum):
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    PROPOSAL = "proposal"
    WON = "won"
    LOST = "lost"


class Lead(BaseMixin, Base):
    __tablename__ = "leads"

    name: Mapped[str] = mapped_column(String(120), index=True)

    phone: Mapped[str] = mapped_column(String(16), index=True)

    email: Mapped[str | None] = mapped_column(String(255), index=True)

    source: Mapped[CustomerSource] = mapped_column(
        Enum(
            CustomerSource,
            name="customer_source",
            values_callable=lambda x: [e.value for e in x],
        ),
        index=True,
    )

    need: Mapped[str | None] = mapped_column(Text)

    expected_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))

    proposal_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))

    stage: Mapped[LeadStage] = mapped_column(
        Enum(
            LeadStage,
            name="lead_stage",
            values_callable=lambda x: [e.value for e in x],
        ),
        default=LeadStage.NEW,
        index=True,
    )

    lost_reason: Mapped[str | None] = mapped_column(Text)

    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("customers.id"), index=True
    )
