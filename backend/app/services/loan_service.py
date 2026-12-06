"""领用和归还是两笔独立事务；使用期间不占用连接或数据库锁。"""
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.crud import chemical as chemical_crud, chemical_bottle as bottle_crud
from app.models.chemical import Chemical
from app.models.chemical_bottle import BottleStatus, ChemicalBottle
from app.models.chemical_loan import ChemicalLoan
from app.models.stock_record import StockRecord, StockRecordType
from app.models.user import User, UserRole
from app.schemas.loan import BorrowRequest, LoanOut, LoanPage, PendingLaboratoryLoanPage, ReturnRequest
from app.services.laboratory_stock_service import change_stock, lock_laboratory_stock


def _query():
    returner = aliased(User)
    return (select(ChemicalLoan, Chemical, ChemicalBottle, User, returner)
            .join(Chemical, Chemical.id == ChemicalLoan.chemical_id)
            .join(ChemicalBottle, ChemicalBottle.id == ChemicalLoan.bottle_id)
            .join(User, User.id == ChemicalLoan.borrower_id)
            .outerjoin(returner, returner.id == ChemicalLoan.returned_by_id))


def _out(row) -> LoanOut:
    loan, chemical, bottle, borrower, returner = row
    return LoanOut(
        id=loan.id, chemical_id=chemical.id, chemical_name=chemical.chinese_name,
        cas_no=chemical.cas_no,
        specification=chemical.specification, purity=chemical.purity,
        bottle_id=bottle.id, bottle_no=bottle.bottle_no, tare_weight=float(bottle.tare_weight), borrower_id=borrower.id,
        borrower_name=borrower.real_name or borrower.username,
        returned_by_id=loan.returned_by_id,
        returned_by_name=(returner.real_name or returner.username) if returner else None,
        weight_before=float(loan.weight_before),
        weight_after=float(loan.weight_after) if loan.weight_after is not None else None,
        quantity=float(loan.weight_before - loan.weight_after) if loan.weight_after is not None else None,
        is_empty=loan.is_empty, purpose=loan.purpose, borrowed_at=loan.borrowed_at,
        returned_at=loan.returned_at, status="borrowed" if loan.active_bottle_id is not None else "returned",
        stock_record_id=loan.stock_record_id,
    )


def get_loan(db: Session, loan_id: int) -> LoanOut:
    row = db.execute(_query().where(ChemicalLoan.id == loan_id)).first()
    if row is None:
        raise HTTPException(404, "领用记录不存在")
    return _out(row)


def list_loans(db: Session, *, page=1, size=20, chemical_id=None, active_only=True,
               borrower_id: int | None = None, laboratory_id: int | None = None,
               bottle_no: str | None = None) -> LoanPage:
    conditions = []
    if active_only:
        conditions.append(ChemicalLoan.active_bottle_id.is_not(None))
    if chemical_id is not None:
        conditions.append(ChemicalLoan.chemical_id == chemical_id)
    if borrower_id is not None:
        conditions.append(ChemicalLoan.borrower_id == borrower_id)
    if laboratory_id is not None:
        conditions.append(ChemicalLoan.laboratory_id == laboratory_id)
    if bottle_no is not None:
        bottle_id = select(ChemicalBottle.id).where(ChemicalBottle.bottle_no == bottle_no).scalar_subquery()
        conditions.append(ChemicalLoan.bottle_id == bottle_id)
    total = db.scalar(select(func.count()).select_from(ChemicalLoan).where(*conditions)) or 0
    rows = db.execute(_query().where(*conditions).order_by(ChemicalLoan.borrowed_at, ChemicalLoan.id)
                      .offset((page - 1) * size).limit(size)).all()
    return LoanPage(items=[_out(row) for row in rows], total=total, page=page, size=size)


def list_laboratory_pending(db: Session, laboratory_id: int, page: int, size: int) -> PendingLaboratoryLoanPage:
    conditions = (ChemicalLoan.laboratory_id == laboratory_id, ChemicalLoan.active_bottle_id.is_not(None))
    total = db.scalar(select(func.count()).select_from(ChemicalLoan).where(*conditions)) or 0
    rows = db.execute(
        select(ChemicalLoan.id, ChemicalLoan.chemical_id, Chemical.chinese_name.label("chemical_name"),
               Chemical.specification, Chemical.purity, ChemicalBottle.bottle_no,
               func.coalesce(func.nullif(User.real_name, ""), User.username).label("borrower_name"),
               ChemicalLoan.borrowed_at)
        .join(Chemical, Chemical.id == ChemicalLoan.chemical_id)
        .join(ChemicalBottle, ChemicalBottle.id == ChemicalLoan.bottle_id)
        .join(User, User.id == ChemicalLoan.borrower_id)
        .where(*conditions)
        .order_by(ChemicalLoan.borrowed_at, ChemicalLoan.id)
        .offset((page - 1) * size)
        .limit(size)
    ).mappings().all()
    return PendingLaboratoryLoanPage(items=rows, total=total, page=page, size=size)


def _lock_bottle(db, chemical_id, bottle_id):
    # 与原库存业务保持品种 -> 瓶 -> 领用单的加锁顺序。
    chemical = chemical_crud.get_chemical_for_update(db, chemical_id)
    bottle = bottle_crud.get_bottle_for_update(db, bottle_id, chemical_id)
    if chemical is None or bottle is None:
        raise HTTPException(404, "试剂瓶或化学品不存在")
    return chemical, bottle


def borrow(
    db: Session, body: BorrowRequest, operator: User, *, laboratory_id: int | None = None, commit: bool = True,
) -> LoanOut:
    try:
        found = bottle_crud.get_bottle_by_no(db, body.bottle_no)
        if found is None or found.is_deleted or (laboratory_id is not None and found.laboratory_id != laboratory_id):
            raise HTTPException(404, "试剂瓶不存在")
        bottle_no = found.bottle_no
        chemical, bottle = _lock_bottle(db, found.chemical_id, found.id)
        if bottle.is_deleted or bottle.bottle_no != bottle_no:
            raise HTTPException(404, "试剂瓶不存在")
        previous = db.scalar(select(ChemicalLoan).where(ChemicalLoan.request_id == str(body.request_id)).with_for_update())
        if previous is not None:
            if (previous.borrower_id != operator.id or previous.bottle_id != bottle.id
                    or previous.weight_before != body.weight_before or previous.purpose != body.purpose):
                raise HTTPException(409, "该请求已提交，请刷新后查看领用状态")
            loan_id = previous.id
        else:
            if bottle.status != BottleStatus.IN_STOCK:
                raise HTTPException(409, "该瓶已被领用、已用完或已报废，请重新选择")
            if body.weight_before < bottle.tare_weight:
                raise HTTPException(400, "领用前毛重不能小于皮重")
            loan = ChemicalLoan(request_id=str(body.request_id), chemical_id=chemical.id,
                                bottle_id=bottle.id, active_bottle_id=bottle.id,
                                laboratory_id=laboratory_id,
                                borrower_id=operator.id, weight_before=body.weight_before, purpose=body.purpose)
            db.add(loan)
            bottle.status = BottleStatus.BORROWED
            # 暂不把整瓶记作消耗；瓶重与总库存保留上次结算值。
            db.flush()
            loan_id = loan.id
        if commit:
            db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "该瓶领用状态已改变，请刷新后重试")
    except Exception:
        db.rollback()
        raise
    return get_loan(db, loan_id)


def return_loan(
    db: Session, body: ReturnRequest, operator: User, *,
    laboratory_id: int | None = None, role: UserRole | None = None, commit: bool = True,
) -> LoanOut:
    try:
        loan = db.get(ChemicalLoan, body.loan_id)
        if (loan is None or (laboratory_id is not None and loan.laboratory_id != laboratory_id)
                or ((role or operator.role) == UserRole.STUDENT and loan.borrower_id != operator.id)):
            raise HTTPException(404, "领用记录不存在")
        chemical, bottle = _lock_bottle(db, loan.chemical_id, loan.bottle_id)
        loan = db.scalar(select(ChemicalLoan).where(ChemicalLoan.id == body.loan_id)
                         .with_for_update().execution_options(populate_existing=True))
        if loan.active_bottle_id is None:
            # 响应丢失后重复提交同一归还不会再次扣库存。
            if loan.returned_by_id != operator.id or loan.weight_after != body.weight_after or loan.return_note != body.note:
                raise HTTPException(409, "该领用单已经结束，请刷新查看")
            if body.is_empty and not loan.is_empty:
                raise HTTPException(409, "该领用单已经结束，请刷新查看")
        else:
            if bottle.status != BottleStatus.BORROWED:
                raise HTTPException(409, "瓶状态与领用单不一致，请联系管理员核对")
            if body.weight_after > loan.weight_before:
                raise HTTPException(400, "领用后毛重不能大于领用前毛重，请核对瓶号及称重")
            if body.weight_after < bottle.tare_weight:
                raise HTTPException(400, "领用后毛重不能小于皮重")
            # 已知皮重时才自动辅助判断；未填皮重的瓶可明确勾选已用完。
            is_empty = body.is_empty or (bottle.tare_weight > 0 and body.weight_after - bottle.tare_weight <= Decimal('0.5'))
            quantity = loan.weight_before - body.weight_after
            loss = bottle.current_weight - loan.weight_before
            residual = body.weight_after if is_empty else Decimal('0')
            summary = lock_laboratory_stock(db, chemical.id, bottle.laboratory_id)
            before_stock = summary.stock if laboratory_id is not None and summary is not None else chemical.stock
            after_stock = before_stock - quantity - loss - residual
            if after_stock < 0:
                raise HTTPException(400, "库存对账异常，请联系管理员按瓶重算库存")
            record = StockRecord(chemical_id=chemical.id, bottle_id=bottle.id, operator_id=loan.borrower_id,
                                 laboratory_id=laboratory_id,
                                 type=StockRecordType.OUT, quantity=quantity, loss_weight=loss,
                                 residual_weight=residual, weight_before=loan.weight_before, weight_after=body.weight_after,
                                 before_stock=before_stock, after_stock=after_stock, purpose=loan.purpose)
            db.add(record)
            db.flush()
            bottle.current_weight = body.weight_after
            bottle.status = BottleStatus.EMPTY if is_empty else BottleStatus.IN_STOCK
            change_stock(chemical, summary, after_stock - before_stock)
            loan.active_bottle_id = None
            loan.weight_after = body.weight_after
            loan.is_empty = is_empty
            loan.returned_by_id = operator.id
            loan.returned_at = func.now()
            loan.return_note = body.note
            loan.stock_record_id = record.id
        if commit:
            db.commit()
        else:
            db.flush()
    except Exception:
        db.rollback()
        raise
    return get_loan(db, body.loan_id)
