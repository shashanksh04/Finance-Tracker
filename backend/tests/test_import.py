"""Bank files: which way each amount goes, and the account it lands in."""
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Account, Transaction, User
from app.schemas.import_schema import ImportOptions
from app.services.categorization_service import CategorizationService
from app.services.import_service import ImportService


@pytest_asyncio.fixture
async def db(monkeypatch):
    async def no_suggestion(self, user_id, text):
        return None
    monkeypatch.setattr(CategorizationService, "suggest_category", no_suggestion)
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        session.add(User(id="me", email="me@example.com", password_hash="x", full_name="me"))
        await session.flush()
        session.add(Account(id="bank", user_id="me", name="Checking", type="checking", balance=1000))
        await session.flush()
        yield session
    await engine.dispose()


def write(tmp_path, *lines):
    path = tmp_path / "file.csv"
    path.write_text("\n".join(lines))
    return str(path)


async def bring_in(db, path, **options):
    """Import the way the website does: with the signs the preview suggests."""
    service = ImportService(db)
    preview = await service.preview("me", path, ImportOptions())
    options = {"positive_amounts": preview.positive_amounts, **options}
    result = await service.execute("me", path, ImportOptions(
        column_mapping=preview.detected_mapping, default_account_id="bank", **options))
    rows = (await db.execute(select(Transaction))).scalars().all()
    balance = await db.scalar(select(Account.balance).where(Account.id == "bank"))
    return result, {t.description: (t.type, float(t.amount)) for t in rows}, float(balance)


@pytest.mark.asyncio
async def test_a_bank_file_with_signed_amounts(db, tmp_path):
    path = write(tmp_path, "Date,Description,Amount", "2026-12-20,Coffee,-4.50", "2026-12-21,Books,-20", "2026-12-22,Pay,100", "2026-12-23,Broken,abc")
    result, rows, balance = await bring_in(db, path)
    assert rows == {"Coffee": ("expense", 4.5), "Books": ("expense", 20), "Pay": ("income", 100)}
    assert balance == 1075.5
    assert (result.imported, result.skipped) == (3, 1)


@pytest.mark.asyncio
async def test_a_card_file_that_writes_purchases_without_a_minus(db, tmp_path):
    path = write(tmp_path, "Date,Description,Amount", "2026-12-20,Coffee,4.50", "2026-12-21,Books,20", "2026-12-22,Refund,-10")
    _, rows, balance = await bring_in(db, path)
    assert rows == {"Coffee": ("expense", 4.5), "Books": ("expense", 20), "Refund": ("income", 10)}
    assert balance == 985.5


@pytest.mark.asyncio
async def test_the_suggested_signs_can_be_changed(db, tmp_path):
    path = write(tmp_path, "Date,Description,Amount", "2026-12-20,Pay,100")
    _, rows, balance = await bring_in(db, path, positive_amounts="income")
    assert rows == {"Pay": ("income", 100)}
    assert balance == 1100


@pytest.mark.asyncio
async def test_a_type_column_decides_and_the_sign_does_not_count_twice(db, tmp_path):
    path = write(tmp_path, "Date,Description,Amount,Type", "2026-12-20,Coffee,-5,debit", "2026-12-21,Pay,100,credit")
    _, rows, balance = await bring_in(db, path)
    assert rows == {"Coffee": ("expense", 5), "Pay": ("income", 100)}
    assert balance == 1095
