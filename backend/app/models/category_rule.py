import uuid
from sqlalchemy import Column, String, Boolean, DateTime, Integer, Numeric, ForeignKey, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class CategoryRule(Base):
    __tablename__ = "category_rules"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    category_id = Column(String(36), ForeignKey("categories.id"), nullable=False)
    contains_keyword = Column(String, nullable=True)
    merchant_name = Column(String, nullable=True)
    min_amount = Column(Numeric, nullable=True)
    max_amount = Column(Numeric, nullable=True)
    priority = Column(Integer, default=0, server_default=text("0"), nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    confidence = Column(Numeric(3, 2), default=0.5)
    hit_count = Column(Integer, default=0)
    miss_count = Column(Integer, default=0)
    last_matched_at = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="rules")
    category = relationship("Category", back_populates="rules")
