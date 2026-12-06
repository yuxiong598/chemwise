"""
出入库业务逻辑：瓶号校验、入库 / 出库事务、行锁、库存快照、记录查询与 Excel 导出
"""
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from itertools import batched
import re

from fastapi import HTTPException, status
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.crud import chemical as chemical_crud
from app.crud import chemical_bottle as bottle_crud
from app.crud import stock_record as record_crud
from app.models.chemical import Chemical
from app.models.chemical_bottle import STOCKED_BOTTLE_STATUSES, BottleStatus, ChemicalBottle
from app.models.laboratory import Laboratory
from app.models.laboratory_stock import LaboratoryStock
from app.models.stock_record import StockRecordType
from app.models.user import User
from app.services import chemical_service
from app.services.label_provider import valid_cas
from app.services.hazard_catalog import add_catalog_categories
from app.services.laboratory_service import get_laboratory
from app.services.laboratory_stock_service import change_stock, lock_laboratory_stock, rebuild_stock_totals, stocked_weight
from app.schemas.bottle import BottleOut, BottleUpdate
from app.schemas.stock import (
    StockCheckOut,
    StockInRequest,
    StockInResponse,
    StockOutRequest,
    StockOutResponse,
    StockRecalcAllOut,
    StockRecalcOut,
    StockRecordOut,
    StockRecordPage,
)

# 出库前重量与瓶记录的容差：1 g 与 1% 取较大值，超过只提示不拦截
WEIGHT_TOLERANCE_G = Decimal("1")
WEIGHT_TOLERANCE_RATIO = Decimal("0.01")
# 参考净量低于该值视为已用完，瓶状态置为 empty，残余带瓶质量一次性核销
EMPTY_NET_THRESHOLD = Decimal("0.5")


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _not_found(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def list_bottles(
    db: Session, chemical_id: int, status_filter: BottleStatus | None = None, *, laboratory_id: int | None = None
) -> list[BottleOut]:
    """查询某个化学品下的所有瓶，可按状态筛选"""
    chemical = chemical_crud.get_chemical(db, chemical_id)
    if chemical is None:
        raise _not_found("化学品不存在")

    bottles = bottle_crud.list_bottles(db, chemical_id, status_filter, laboratory_id)
    return [BottleOut.model_validate(b) for b in bottles]


def get_bottle_or_404(db: Session, bottle_no: str, *, laboratory_id: int | None = None) -> BottleOut:
    """按瓶号查询试剂瓶"""
    bottle = bottle_crud.get_bottle_by_no(db, bottle_no)
    if bottle is None or bottle.is_deleted or (laboratory_id is not None and bottle.laboratory_id != laboratory_id):
        raise _not_found("试剂瓶不存在")
    return BottleOut.model_validate(bottle)


def _lock_manageable_bottle(db: Session, chemical_id: int, bottle_id: int, laboratory_id: int | None) -> tuple[Chemical, ChemicalBottle]:
    chemical = chemical_crud.get_chemical_for_update(db, chemical_id)
    if chemical is None:
        raise _not_found("化学品不存在")
    bottle = bottle_crud.get_bottle_for_update(db, bottle_id, chemical_id)
    if bottle is None or bottle.is_deleted or (laboratory_id is not None and bottle.laboratory_id != laboratory_id):
        raise _not_found("试剂瓶不存在")
    if bottle.status == BottleStatus.BORROWED:
        raise HTTPException(409, "该瓶领用中，请完成归还后再操作")
    return chemical, bottle


def update_bottle(db: Session, chemical_id: int, bottle_id: int, body: BottleUpdate, *, laboratory_id: int | None = None) -> BottleOut:
    try:
        chemical, bottle = _lock_manageable_bottle(db, chemical_id, bottle_id, laboratory_id)
        old_weight = stocked_weight(bottle)
        changes = body.model_dump(exclude_unset=True)
        for field, value in changes.items():
            if field == "remark":
                value = value or None
            setattr(bottle, field, value)
        if changes.keys() & {"tare_weight", "initial_weight", "current_weight", "status"}:
            if bottle.initial_weight <= bottle.tare_weight:
                raise _bad_request("入库毛重必须大于皮重")
            if bottle.current_weight < bottle.tare_weight:
                raise _bad_request("当前毛重不能小于皮重")
            if bottle.status == BottleStatus.IN_STOCK and bottle.current_weight == bottle.tare_weight:
                raise _bad_request("在库瓶的当前毛重必须大于皮重")
        delta = stocked_weight(bottle) - old_weight
        if delta:
            summary = lock_laboratory_stock(db, chemical_id, bottle.laboratory_id)
            change_stock(chemical, summary, delta)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "该瓶号已使用，请输入其他瓶号") from None
    except Exception:
        db.rollback()
        raise
    return BottleOut.model_validate(bottle)


def delete_bottle(db: Session, chemical_id: int, bottle_id: int, *, laboratory_id: int | None = None) -> None:
    try:
        chemical, bottle = _lock_manageable_bottle(db, chemical_id, bottle_id, laboratory_id)
        summary = lock_laboratory_stock(db, chemical_id, bottle.laboratory_id)
        change_stock(chemical, summary, -stocked_weight(bottle), bottle_delta=-1)
        bottle.is_deleted = True
        db.commit()
    except Exception:
        db.rollback()
        raise


def _record_out(
    record,
    *,
    chemical_name: str,
    cas_no: str | None,
    bottle_no: str,
    operator_name: str,
) -> StockRecordOut:
    """把 ORM 记录转成带名称的响应对象"""
    return StockRecordOut(
        id=record.id,
        type=record.type,
        quantity=float(record.quantity),
        loss_weight=float(record.loss_weight),
        residual_weight=float(record.residual_weight),
        weight_before=float(record.weight_before) if record.weight_before is not None else None,
        weight_after=float(record.weight_after) if record.weight_after is not None else None,
        before_stock=float(record.before_stock),
        after_stock=float(record.after_stock),
        purpose=record.purpose,
        created_at=record.created_at,
        chemical_id=record.chemical_id,
        chemical_name=chemical_name,
        cas_no=cas_no,
        bottle_id=record.bottle_id,
        bottle_no=bottle_no,
        operator_id=record.operator_id,
        operator_name=operator_name,
    )


def stock_in(
    db: Session, body: StockInRequest, operator: User, *, laboratory_id: int | None = None, commit: bool = True,
) -> StockInResponse:
    """
    入库：管理员和有实验室入库权限的老师
    - 实验室空瓶不复用：瓶号已存在（无论状态）直接拒绝
    - 库存按带瓶毛重记录；皮重只作参考净量，不参与库存扣减
    - 同一事务内锁品种行、建瓶、写流水、累加带瓶库存
    """
    operator_name = operator.real_name or operator.username

    try:
        # 1. 锁定品种行（所有入库 / 出库都先锁品种，保证加锁顺序一致）
        if body.new_chemical is not None:
            data = body.new_chemical
            chemical_service.get_category_or_404(db, data.category_id)
            if data.cas_no and not valid_cas(data.cas_no):
                raise _bad_request("请核对 CAS 号格式和校验位")
            chemical_service._check_duplicate(
                db, data.cas_no, data.specification, data.purity, duplicate_message="该化学品已入库"
            )
            chemical = Chemical(**chemical_service.chemical_create_data(db, data), stock=Decimal("0"))
            db.add(chemical)
            db.flush()
        else:
            chemical = chemical_crud.get_chemical_for_update(db, body.chemical_id)
        if chemical is None:
            raise _not_found("化学品不存在")

        # 2. 瓶号唯一；实验室空瓶不复用，存在即拒绝
        bottle = bottle_crud.get_bottle_by_no(db, body.bottle_no, for_update=True)
        if bottle is not None:
            raise _bad_request("该瓶号已使用，实验室空瓶不复用")

        tare = body.tare_weight if body.tare_weight is not None else Decimal("0")
        if body.gross_weight <= tare:
            raise _bad_request("毛重必须大于皮重")

        add_catalog_categories(db, chemical)
        summary = lock_laboratory_stock(db, chemical.id, laboratory_id, create=True)
        before_stock = summary.stock if summary is not None else chemical.stock
        bottle = ChemicalBottle(
            bottle_no=body.bottle_no,
            chemical_id=chemical.id,
            laboratory_id=laboratory_id,
            tare_weight=tare,
            initial_weight=body.gross_weight,
            current_weight=body.gross_weight,
            status=BottleStatus.IN_STOCK,
        )
        db.add(bottle)
        db.flush()  # 拿到瓶 id

        # 3. 入库量 = 带瓶毛重；写流水并累加带瓶库存
        quantity = body.gross_weight
        after_stock = before_stock + quantity
        record = record_crud.create_record(
            db,
            {
                "chemical_id": chemical.id,
                "bottle_id": bottle.id,
                "laboratory_id": laboratory_id,
                "operator_id": operator.id,
                "type": StockRecordType.IN,
                "quantity": quantity,
                "loss_weight": Decimal("0"),
                "residual_weight": Decimal("0"),
                "weight_before": None,
                "weight_after": body.gross_weight,
                "before_stock": before_stock,
                "after_stock": after_stock,
                "purpose": body.purpose,
            },
        )
        change_stock(chemical, summary, quantity, bottle_delta=1)

        # 有逐笔凭据时，由调用方一起提交凭据、流水、瓶和库存。
        if commit:
            db.commit()
        else:
            db.flush()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        # 并发下同一瓶号被抢先插入时由唯一索引兜底
        db.rollback()
        raise _bad_request("瓶号已存在或数据冲突，请重试")
    except Exception:
        db.rollback()
        raise

    db.refresh(record)
    db.refresh(bottle)
    db.refresh(chemical)

    return StockInResponse(
        record=_record_out(
            record,
            chemical_name=chemical.chinese_name,
            cas_no=chemical.cas_no,
            bottle_no=bottle.bottle_no,
            operator_name=operator_name,
        ),
        bottle=BottleOut.model_validate(bottle),
        chemical_stock=float(record.after_stock),
    )


def stock_out(
    db: Session, body: StockOutRequest, operator: User, *, laboratory_id: int | None = None, commit: bool = True,
) -> StockOutResponse:
    """
    出库：登录用户均可（学生可出库）
    - 用量 Q = 出库前毛重 - 出库后毛重
    - 未登记损耗 L = 瓶记录毛重 - 实际出库前毛重（负数表示瓶变重）
    - 空瓶残余 R = 出库后毛重（仅当参考净量 <= 0.5 g 置 empty 时）
    - 带瓶库存 after = before - Q - L - R
    - 先用无锁查询拿到瓶所属品种，再按「品种 -> 瓶」的固定顺序加行锁
    """
    operator_name = operator.real_name or operator.username
    weight_warning = None

    try:
        # 1. 先查瓶，拿到 chemical_id（chemical_id 不会变，读一次即可）
        bottle = bottle_crud.get_bottle_by_no(db, body.bottle_no)
        if bottle is None or bottle.is_deleted or (laboratory_id is not None and bottle.laboratory_id != laboratory_id):
            raise _not_found("试剂瓶不存在")
        bottle_no = bottle.bottle_no

        # 2. 锁品种，再锁瓶（与入库保持同样顺序）
        chemical = chemical_crud.get_chemical_for_update(db, bottle.chemical_id)
        if chemical is None:
            raise _bad_request("该瓶所属化学品不存在或已删除")

        bottle = bottle_crud.get_bottle_for_update(db, bottle.id, chemical.id)
        if bottle is None or bottle.is_deleted or bottle.bottle_no != bottle_no:
            raise _not_found("试剂瓶不存在")

        if bottle.status == BottleStatus.SCRAPPED:
            raise _bad_request("该瓶已报废，不能出库")
        if bottle.status == BottleStatus.BORROWED:
            raise _bad_request("该瓶领用中，请通过化学品归还模块结算")
        if bottle.status != BottleStatus.IN_STOCK:
            raise _bad_request("该瓶已用完，不能出库")

        if body.weight_after >= body.weight_before:
            raise _bad_request("出库后毛重必须小于出库前毛重")
        if body.weight_after < bottle.tare_weight:
            raise _bad_request("出库后毛重不能小于皮重")

        quantity = body.weight_before - body.weight_after
        if quantity <= 0:
            raise _bad_request("出库量必须大于 0")

        # 3. 与瓶记录比较：损耗 = 瓶记录毛重 - 实际出库前毛重
        expected = bottle.current_weight
        loss = expected - body.weight_before
        tolerance = max(WEIGHT_TOLERANCE_G, expected * WEIGHT_TOLERANCE_RATIO)
        if abs(loss) > tolerance:
            weight_warning = (
                f"出库前重量与瓶记录相差 {float(abs(loss)):.2f} g，"
                "已按未登记损耗调账，请确认是否拿错瓶"
            )

        # 4. 空瓶：参考净量 <= 0.5 g 时置 empty，剩余带瓶质量一次性核销
        will_be_empty = (body.weight_after - bottle.tare_weight) <= EMPTY_NET_THRESHOLD
        residual = body.weight_after if will_be_empty else Decimal("0")

        summary = lock_laboratory_stock(db, chemical.id, bottle.laboratory_id)
        before_stock = summary.stock if laboratory_id is not None and summary is not None else chemical.stock
        after_stock = before_stock - quantity - loss - residual
        if after_stock < 0:
            raise _bad_request("库存对账异常：用量/损耗大于当前库存，请先按瓶重算库存")

        # 5. 写流水、更新瓶、扣减带瓶库存
        record = record_crud.create_record(
            db,
            {
                "chemical_id": chemical.id,
                "bottle_id": bottle.id,
                "laboratory_id": laboratory_id,
                "operator_id": operator.id,
                "type": StockRecordType.OUT,
                "quantity": quantity,
                "loss_weight": loss,
                "residual_weight": residual,
                "weight_before": body.weight_before,
                "weight_after": body.weight_after,
                "before_stock": before_stock,
                "after_stock": after_stock,
                "purpose": body.purpose,
            },
        )

        bottle.current_weight = body.weight_after
        if will_be_empty:
            bottle.status = BottleStatus.EMPTY
        change_stock(chemical, summary, after_stock - before_stock)

        if commit:
            db.commit()
        else:
            db.flush()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    db.refresh(record)
    db.refresh(bottle)
    db.refresh(chemical)

    return StockOutResponse(
        record=_record_out(
            record,
            chemical_name=chemical.chinese_name,
            cas_no=chemical.cas_no,
            bottle_no=bottle.bottle_no,
            operator_name=operator_name,
        ),
        bottle=BottleOut.model_validate(bottle),
        chemical_stock=float(record.after_stock),
        weight_warning=weight_warning,
    )


# ==================== 库存对账 / 重算 ====================

def _bottle_stock_sum(db: Session, chemical_id: int, *, laboratory_id: int | None = None) -> Decimal:
    """在库及领用中瓶的账面毛重汇总，领用中用量尚待归还结算。"""
    conditions = (
        ChemicalBottle.chemical_id == chemical_id,
        ChemicalBottle.is_deleted.is_(False),
        ChemicalBottle.status.in_(STOCKED_BOTTLE_STATUSES),
    )
    if laboratory_id is not None:
        conditions += (ChemicalBottle.laboratory_id == laboratory_id,)
    stmt = select(func.coalesce(func.sum(ChemicalBottle.current_weight), 0)).where(*conditions)
    return db.scalar(stmt) or Decimal("0")


def get_stock_check(db: Session, chemical_id: int, *, laboratory_id: int | None = None) -> StockCheckOut:
    """对比缓存库存与按瓶汇总，只读"""
    chemical = chemical_crud.get_chemical(db, chemical_id)
    if chemical is None:
        raise _not_found("化学品不存在")

    bottle_sum = _bottle_stock_sum(db, chemical_id, laboratory_id=laboratory_id)
    summary = db.get(LaboratoryStock, (laboratory_id, chemical_id)) if laboratory_id is not None else None
    cached = chemical.stock if laboratory_id is None else (summary.stock if summary is not None else Decimal("0"))
    return StockCheckOut(
        chemical_id=chemical.id,
        chinese_name=chemical.chinese_name,
        stock_cached=float(cached),
        stock_bottles=float(bottle_sum),
        diff=float(bottle_sum - cached),
    )


def _lock_laboratories_for_recalc(db: Session) -> None:
    # 与正常库存写入一致，先锁实验室，再锁品种；补建汇总时也会检查实验室外键。
    db.scalars(select(Laboratory.id).order_by(Laboratory.id).with_for_update()).all()


def recalc_stock(db: Session, chemical_id: int, *, laboratory_id: int | None = None) -> StockRecalcOut:
    """按在库瓶重算单个品种的带瓶库存，仅管理员"""
    try:
        _lock_laboratories_for_recalc(db)
        chemical = chemical_crud.get_chemical_for_update(db, chemical_id)
        if chemical is None:
            raise _not_found("化学品不存在")

        old_stock = chemical.stock
        if laboratory_id is not None:
            summary = db.get(LaboratoryStock, (laboratory_id, chemical_id), with_for_update=True, populate_existing=True)
            old_stock = summary.stock if summary is not None else Decimal("0")
        laboratory_weights = rebuild_stock_totals(db, [chemical])
        new_stock = chemical.stock if laboratory_id is None else laboratory_weights.get((laboratory_id, chemical_id), Decimal("0"))
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    return StockRecalcOut(
        chemical_id=chemical.id,
        chinese_name=chemical.chinese_name,
        old_stock=float(old_stock),
        new_stock=float(new_stock),
        diff=float(new_stock - old_stock),
    )


def recalc_all_stocks(db: Session) -> StockRecalcAllOut:
    """按在库瓶重算全部未删除品种的库存，仅管理员"""
    items: list[StockRecalcOut] = []
    changed = 0
    try:
        _lock_laboratories_for_recalc(db)
        chemicals = list(
            db.scalars(
                select(Chemical)
                .where(Chemical.is_deleted.is_(False))
                .order_by(Chemical.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        for batch in batched(chemicals, 500):
            old_stocks = {chemical.id: chemical.stock for chemical in batch}
            rebuild_stock_totals(db, batch)
            for chemical in batch:
                old_stock = old_stocks[chemical.id]
                diff = chemical.stock - old_stock
                if diff:
                    changed += 1
                items.append(
                    StockRecalcOut(
                        chemical_id=chemical.id,
                        chinese_name=chemical.chinese_name,
                        old_stock=float(old_stock),
                        new_stock=float(chemical.stock),
                        diff=float(diff),
                    )
                )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return StockRecalcAllOut(items=items, changed=changed)


# ==================== 记录查询与导出 ====================

EXPORT_HEADERS = [
    "序号",
    "类型",
    "瓶码",
    "化学品名称",
    "CAS号",
    "规格",
    "纯度",
    "入库量(带瓶,g)",
    "出库前(带瓶,g)",
    "出库后(带瓶,g)",
    "出库量(带瓶差值,g)",
    "未登记损耗(g)",
    "空瓶残余(g)",
    "操作前库存(带瓶,g)",
    "操作后库存(带瓶,g)",
    "操作人员",
    "用途",
    "操作时间",
]

EXPORT_COLUMN_WIDTHS = [
    6, 8, 18, 16, 14, 10, 8, 16, 16, 16, 18, 14, 14, 18, 18, 12, 20, 20
]


def _record_out_from_orm(record) -> StockRecordOut:
    """记录已预加载 chemical / bottle / operator，转成响应对象"""
    return _record_out(
        record,
        chemical_name=record.chemical.chinese_name,
        cas_no=record.chemical.cas_no,
        bottle_no=record.bottle.bottle_no,
        operator_name=record.operator.real_name or record.operator.username,
    )


def _validate_date_range(start_date: date | None, end_date: date | None) -> None:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise _bad_request("开始日期不能晚于结束日期")


def list_records(
    db: Session,
    *,
    page: int,
    size: int,
    record_type: StockRecordType | None = None,
    chemical_id: int | None = None,
    operator_id: int | None = None,
    operator_keyword: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
    laboratory_id: int | None = None,
) -> StockRecordPage:
    """出入库记录分页查询"""
    _validate_date_range(start_date, end_date)

    records, total = record_crud.list_records(
        db,
        page=page,
        size=size,
        record_type=record_type,
        chemical_id=chemical_id,
        operator_id=operator_id,
        operator_keyword=operator_keyword.strip() if operator_keyword else None,
        start_date=start_date,
        end_date=end_date,
        keyword=keyword.strip() if keyword else None,
        laboratory_id=laboratory_id,
    )
    return StockRecordPage(
        items=[_record_out_from_orm(record) for record in records],
        total=total,
        page=page,
        size=size,
    )


def export_records(
    db: Session,
    *,
    record_type: StockRecordType | None = None,
    chemical_id: int | None = None,
    operator_id: int | None = None,
    operator_keyword: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
    record_ids: list[int] | None = None,
    laboratory_id: int | None = None,
) -> tuple[bytes, str]:
    """按筛选条件或明确 ID 导出 xlsx，返回 (文件内容, 文件名)。"""
    _validate_date_range(start_date, end_date)
    keyword = keyword.strip() if keyword else None
    operator_keyword = operator_keyword.strip() if operator_keyword else None
    if record_ids is not None and not record_ids:
        raise _bad_request("请至少选择一条日志")

    records = record_crud.list_all_records(
        db,
        record_type=record_type,
        chemical_id=chemical_id,
        operator_id=operator_id,
        operator_keyword=operator_keyword,
        start_date=start_date,
        end_date=end_date,
        keyword=keyword,
        record_ids=record_ids,
        laboratory_id=laboratory_id,
    )
    if record_ids is not None and len(records) != len(set(record_ids)):
        raise _bad_request("部分所选日志不存在或不符合条件，请刷新后重新选择")

    now = datetime.now()
    laboratory_name = get_laboratory(db, laboratory_id).name if laboratory_id is not None else None
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "出入库记录"
    sheet.sheet_view.showGridLines = False

    # 标题行
    sheet.merge_cells("A1:R1")
    title_cell = sheet["A1"]
    title_cell.value = (
        f"化学品出入库记录 · {laboratory_name}（库存按带瓶质量）"
        if laboratory_name else "化学品出入库记录（库存按带瓶质量）"
    )
    title_cell.font = Font(size=14, bold=True)
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[1].height = 28

    # 筛选说明行
    filter_parts = [
        f"导出时间：{now:%Y-%m-%d %H:%M:%S}",
        f"记录数：{len(records)}",
    ]
    filter_parts.append("导出范围：所选日志" if record_ids is not None else "导出范围：全部筛选结果")
    if record_type is not None:
        filter_parts.append("类型：" + ("入库" if record_type == StockRecordType.IN else "出库"))
    if chemical_id is not None:
        filter_parts.append(f"化学品ID：{chemical_id}")
    if operator_id is not None:
        filter_parts.append(f"操作人ID：{operator_id}")
    if operator_keyword:
        filter_parts.append(f"操作人：{operator_keyword}")
    if start_date is not None:
        filter_parts.append(f"开始日期：{start_date}")
    if end_date is not None:
        filter_parts.append(f"结束日期：{end_date}")
    if keyword:
        filter_parts.append(f"关键字：{keyword}")
    sheet.merge_cells("A2:R2")
    summary_cell = sheet["A2"]
    summary_cell.value = "；".join(filter_parts)
    summary_cell.font = Font(size=10, color="595959")
    summary_cell.alignment = Alignment(horizontal="left", vertical="center")

    # 表头
    header_fill = PatternFill("solid", fgColor="D9E2F3")
    thin = Side(style="thin", color="B0B0B0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")
    right = Alignment(horizontal="right", vertical="center")

    for col, header in enumerate(EXPORT_HEADERS, 1):
        cell = sheet.cell(row=3, column=col, value=header)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = center
        cell.border = border
    sheet.row_dimensions[3].height = 24

    # 数据行
    for index, record in enumerate(records, 1):
        row = index + 3
        is_in = record.type == StockRecordType.IN
        values = [
            index,
            "入库" if is_in else "出库",
            record.bottle.bottle_no,
            record.chemical.chinese_name,
            record.chemical.cas_no or "",
            record.chemical.specification or "",
            record.chemical.purity or "",
            float(record.quantity) if is_in else None,
            float(record.weight_before)
            if (not is_in and record.weight_before is not None)
            else None,
            float(record.weight_after)
            if (not is_in and record.weight_after is not None)
            else None,
            float(record.quantity) if not is_in else None,
            float(record.loss_weight) if not is_in else None,
            float(record.residual_weight) if not is_in else None,
            float(record.before_stock),
            float(record.after_stock),
            record.operator.real_name or record.operator.username,
            record.purpose or "",
            record.created_at.strftime("%Y-%m-%d %H:%M:%S") if record.created_at else "",
        ]
        for col, value in enumerate(values, 1):
            cell = sheet.cell(row=row, column=col, value=value)
            cell.border = border
            if col in (1, 2, 18):
                cell.alignment = center
            elif col in (8, 9, 10, 11, 12, 13, 14, 15):
                cell.alignment = right
                cell.number_format = "0.00"

    for col, width in enumerate(EXPORT_COLUMN_WIDTHS, 1):
        sheet.column_dimensions[get_column_letter(col)].width = width

    sheet.freeze_panes = "A4"
    sheet.auto_filter.ref = f"A3:R{3 + len(records)}" if records else "A3:R3"

    buffer = BytesIO()
    workbook.save(buffer)
    filename = f"出入库记录_{now:%Y%m%d_%H%M%S}.xlsx"
    if laboratory_name:
        safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", laboratory_name).strip(" .") or str(laboratory_id)
        filename = f"出入库记录_{safe_name}_{now:%Y%m%d_%H%M%S}.xlsx"
    return buffer.getvalue(), filename
