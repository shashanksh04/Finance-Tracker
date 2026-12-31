from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from sqlalchemy.orm import joinedload
from datetime import datetime, timezone
from app.models.account import Account
from app.models.alert import Alert
from app.models.bill import Bill
from app.models.transaction import Transaction
from app.schemas.bill import BillCreate, BillPay, BillUpdate
from app.schemas.transaction import TransactionCreate
from app.services.ownership import require_owned_category
from fastapi import HTTPException, status, UploadFile
import os
from app.core.config import settings
from app.services.ocr_service import OCRService
from app.services.transaction_service import TransactionService
from app.services.updates import apply_changes


class BillService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, user_id: str, data: BillCreate) -> dict:
        await require_owned_category(self.db, user_id, data.category_id)
        bill = Bill(user_id=user_id, **data.model_dump())
        self.db.add(bill)
        await self.db.flush()
        await self.db.refresh(bill, ["category"])
        return await self._enrich(bill)

    async def get_all(self, user_id: str, unpaid_only: bool = False) -> list[dict]:
        query = select(Bill).options(joinedload(Bill.category)).where(Bill.user_id == user_id, Bill.deleted_at.is_(None))
        if unpaid_only:
            query = query.where(Bill.is_paid == False)
        result = await self.db.execute(query.order_by(Bill.due_date))
        bills = list(result.unique().scalars().all())
        paid_from = await self._paid_from(user_id)
        return [await self._enrich(b, paid_from) for b in bills]

    async def get_by_id(self, user_id: str, bill_id: str) -> dict:
        result = await self.db.execute(
            select(Bill).options(joinedload(Bill.category)).where(Bill.id == bill_id, Bill.user_id == user_id, Bill.deleted_at.is_(None))
        )
        bill = result.unique().scalar_one_or_none()
        if not bill:
            raise HTTPException(status_code=404, detail="Bill not found")
        return await self._enrich(bill)

    async def update(self, user_id: str, bill_id: str, data: BillUpdate) -> dict:
        result = await self.db.execute(
            select(Bill).options(joinedload(Bill.category)).where(Bill.id == bill_id, Bill.user_id == user_id, Bill.deleted_at.is_(None))
        )
        bill = result.unique().scalar_one_or_none()
        if not bill:
            raise HTTPException(status_code=404, detail="Bill not found")
        await require_owned_category(self.db, user_id, data.category_id, current=bill.category_id)
        apply_changes(bill, data.model_dump(exclude_unset=True))
        await self.db.flush()
        await self.db.refresh(bill)
        return await self._enrich(bill)

    async def pay(self, user_id: str, bill_id: str, data: BillPay) -> dict:
        """Mark a bill paid and, if an account is given, take the money out of it."""
        bill = await self._lock(user_id, bill_id)
        if bill.is_paid:
            raise HTTPException(status_code=409, detail="This bill is already marked as paid")
        if data.account_id:
            created = await TransactionService(self.db).create(user_id, TransactionCreate(
                account_id=data.account_id, category_id=bill.category_id, amount=data.amount or float(bill.amount),
                type="expense", description=bill.name, date=data.paid_date,
            ))
            payment = await self.db.get(Transaction, created["id"])
            payment.bill_id = bill.id
        bill.is_paid, bill.paid_date = True, data.paid_date
        await self._clear_alerts(bill)
        await self.db.flush()
        return await self.get_by_id(user_id, bill_id)

    async def unpay(self, user_id: str, bill_id: str) -> dict:
        """Undo `pay`: the bill is due again and the payment it recorded is removed."""
        bill = await self._lock(user_id, bill_id)
        payments = await self.db.execute(select(Transaction.id).where(
            Transaction.bill_id == bill.id, Transaction.user_id == user_id, Transaction.deleted_at.is_(None)))
        for txn_id in payments.scalars().all():
            await TransactionService(self.db).delete(user_id, txn_id)
        bill.is_paid, bill.paid_date = False, None
        await self.db.flush()
        return await self.get_by_id(user_id, bill_id)

    async def _clear_alerts(self, bill: Bill) -> None:
        """A settled bill needs no attention. If it is due again after an undo, a new alert is made."""
        await self.db.execute(update(Alert).where(
            Alert.user_id == bill.user_id, Alert.type == "bill_due", Alert.deleted_at.is_(None),
            Alert.title.in_((f"{bill.name} is due", f"{bill.name} is overdue")),
        ).values(deleted_at=datetime.now(timezone.utc).replace(tzinfo=None)))

    async def _lock(self, user_id: str, bill_id: str) -> Bill:
        """The bill, held so that two taps cannot pay it twice."""
        bill = (await self.db.execute(
            select(Bill).where(Bill.id == bill_id, Bill.user_id == user_id, Bill.deleted_at.is_(None)).with_for_update()
        )).scalar_one_or_none()
        if not bill:
            raise HTTPException(status_code=404, detail="Bill not found")
        return bill

    async def _paid_from(self, user_id: str, bill_id: str | None = None) -> dict[str, str]:
        """The account each recorded bill payment came from, by bill."""
        where = [Transaction.user_id == user_id, Transaction.deleted_at.is_(None)]
        where.append(Transaction.bill_id == bill_id if bill_id else Transaction.bill_id.isnot(None))
        rows = await self.db.execute(
            select(Transaction.bill_id, Account.name).join(Account, Account.id == Transaction.account_id).where(*where))
        return dict(rows.tuples().all())

    async def delete(self, user_id: str, bill_id: str) -> bool:
        result = await self.db.execute(
            select(Bill).where(Bill.id == bill_id, Bill.user_id == user_id, Bill.deleted_at.is_(None))
        )
        bill = result.scalar_one_or_none()
        if not bill:
            raise HTTPException(status_code=404, detail="Bill not found")
        await self._clear_alerts(bill)
        bill.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
        await self.db.flush()
        return True

    async def upload_file(self, user_id: str, bill_id: str, file: UploadFile) -> dict:
        import aiofiles
        result = await self.db.execute(
            select(Bill).options(joinedload(Bill.category)).where(Bill.id == bill_id, Bill.user_id == user_id, Bill.deleted_at.is_(None))
        )
        bill = result.unique().scalar_one_or_none()
        if not bill:
            raise HTTPException(status_code=404, detail="Bill not found")
        ALLOWED_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".tiff"}
        raw_ext = os.path.splitext(file.filename)[1].lower() if file.filename else ""
        if raw_ext not in ALLOWED_EXT:
            raise HTTPException(status_code=400, detail=f"Unsupported file type: {raw_ext}")
        MAX_SIZE = 10 * 1024 * 1024
        content = await file.read()
        if len(content) > MAX_SIZE:
            raise HTTPException(status_code=413, detail="File too large (max 10MB)")
        if len(content) == 0:
            raise HTTPException(status_code=400, detail="Empty file")
        ext = raw_ext
        file_path = os.path.join(settings.UPLOAD_DIR, "bills", f"{bill_id}{ext}")
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        async with aiofiles.open(file_path, "wb") as f:
            await f.write(content)
        bill.file_path = file_path
        ocr_text = await OCRService.extract_text(file_path)
        parsed = OCRService.parse_bill_text(ocr_text)
        bill.ocr_text = ocr_text
        await self.db.flush()
        await self.db.refresh(bill)
        enriched = await self._enrich(bill)
        enriched["extracted_amount"] = parsed["amount"]
        enriched["extracted_due_date"] = parsed["due_date"]
        enriched["extracted_merchant"] = parsed["merchant"]
        enriched["confidence"] = parsed["confidence"]
        return enriched

    async def _enrich(self, bill: Bill, paid_from: dict[str, str] | None = None) -> dict:
        if paid_from is None:
            paid_from = await self._paid_from(bill.user_id, bill.id) if bill.is_paid else {}
        cat_name = None
        if bill.category:
            cat_name = bill.category.name
        return {
            "id": bill.id,
            "user_id": bill.user_id,
            "name": bill.name,
            "amount": float(bill.amount),
            "due_date": bill.due_date.isoformat() if bill.due_date else None,
            "file_path": bill.file_path,
            "ocr_text": bill.ocr_text,
            "is_paid": bill.is_paid,
            "paid_date": bill.paid_date.isoformat() if bill.paid_date else None,
            "paid_from": paid_from.get(bill.id) if bill.is_paid else None,
            "category_id": bill.category_id,
            "category_name": cat_name,
            "notes": bill.notes,
            "created_at": bill.created_at.isoformat() if bill.created_at else None,
            "updated_at": bill.updated_at.isoformat() if bill.updated_at else None,
        }
