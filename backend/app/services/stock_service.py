"""
出入库业务逻辑：瓶号校验、入库 / 出库事务、行锁、库存快照、记录查询与 Excel 导出
"""
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from fastapi import HTTPException, status
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.crud import chemical as chemical_crud
from app.crud import chemical_bottle as bottle_crud
from app.crud import stock_record as record_crud
from app.models.chemical_bottle import BottleStatus, ChemicalBottle
from app.models.stock_record import StockRecordType
from app.models.user import User
from app.schemas.bottle import BottleOut
from app.schemas.stock import (
    StockInRequest,
    StockInResponse,
    StockOutRequest,
    StockOutResponse,
    StockRecordOut,
    StockRecordPage,
)

# 出库前重量与瓶记录的容差：1 g 与 1% 取较大值，超过只提示不拦截
WEIGHT_TOLERANCE_G = Decimal("1")
WEIGHT_TOLERANCE_RATIO = Decimal("0.01")
# 净量低于该值视为已用完，瓶状态置为 empty
EMPTY_NET_THRESHOLD = Decimal("0.5")


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _not_found(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def list_bottles(
    db: Session, chemical_id: int, status_filter: BottleStatus | None = None
) -> list[BottleOut]:
    """查询某个化学品下的所有瓶，可按状态筛选"""
    chemical = chemical_crud.get_chemical(db, chemical_id)
    if chemical is None:
        raise _not_found("化学品不存在")

    bottles = bottle_crud.list_bottles(db, chemical_id, status_filter)
    return [BottleOut.model_validate(b) for b in bottles]


def get_bottle_or_404(db: Session, bottle_no: str) -> BottleOut:
    """按瓶号查询试剂瓶"""
    bottle = bottle_crud.get_bottle_by_no(db, bottle_no)
    if bottle is None:
        raise _not_found("试剂瓶不存在")
    return BottleOut.model_validate(bottle)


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


def stock_in(db: Session, body: StockInRequest, operator: User) -> StockInResponse:
    """
    入库：仅管理员
    - 同一事务内锁定化学品行，再按瓶号锁定 / 新建瓶
    - 新瓶：创建；已用完的旧瓶：复用；仍在库 / 已报废 / 属于其他品种：拒绝
    - 净量 = 毛重 - 皮重，写入流水并累加品种总库存
    """
    operator_name = operator.real_name or operator.username

    try:
        # 1. 锁定品种行（所有入库 / 出库都先锁品种，保证加锁顺序一致）
        chemical = chemical_crud.get_chemical_for_update(db, body.chemical_id)
        if chemical is None:
            raise _not_found("化学品不存在")

        # 2. 按瓶号找瓶并加锁
        bottle = bottle_crud.get_bottle_by_no(db, body.bottle_no, for_update=True)

        if bottle is not None:
            if bottle.chemical_id != chemical.id:
                raise _bad_request("该瓶号已绑定其他化学品，不能入库")
            if bottle.status == BottleStatus.SCRAPPED:
                raise _bad_request("该瓶已报废，不能入库")
            if bottle.status == BottleStatus.IN_STOCK:
                raise _bad_request("该瓶仍在库，不能重复入库")

            # 已用完的瓶：复用，皮重不传则沿用原值
            tare = body.tare_weight if body.tare_weight is not None else bottle.tare_weight
            if body.gross_weight <= tare:
                raise _bad_request("毛重必须大于皮重")

            bottle.tare_weight = tare
            bottle.initial_weight = body.gross_weight
            bottle.current_weight = body.gross_weight
            bottle.status = BottleStatus.IN_STOCK
        else:
            # 新瓶：皮重不传按 0 处理
            tare = body.tare_weight if body.tare_weight is not None else Decimal("0")
            if body.gross_weight <= tare:
                raise _bad_request("毛重必须大于皮重")

            bottle = ChemicalBottle(
                bottle_no=body.bottle_no,
                chemical_id=chemical.id,
                tare_weight=tare,
                initial_weight=body.gross_weight,
                current_weight=body.gross_weight,
                status=BottleStatus.IN_STOCK,
            )
            db.add(bottle)
            db.flush()  # 拿到瓶 id

        quantity = body.gross_weight - tare
        if quantity <= 0:
            raise _bad_request("入库净量必须大于 0")

        # 3. 写流水 + 累加品种总库存
        before_stock = chemical.stock
        after_stock = before_stock + quantity
        record = record_crud.create_record(
            db,
            {
                "chemical_id": chemical.id,
                "bottle_id": bottle.id,
                "operator_id": operator.id,
                "type": StockRecordType.IN,
                "quantity": quantity,
                "weight_before": None,
                "weight_after": body.gross_weight,
                "before_stock": before_stock,
                "after_stock": after_stock,
                "purpose": body.purpose,
            },
        )
        chemical.stock = after_stock

        # 4. 提交事务：流水、瓶、库存任意一步失败都整体回滚
        db.commit()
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
        chemical_stock=float(chemical.stock),
    )


def stock_out(db: Session, body: StockOutRequest, operator: User) -> StockOutResponse:
    """
    出库：登录用户均可（学生可出库）
    - 用量 = 出库前毛重 - 出库后毛重
    - 先用无锁查询拿到瓶所属品种，再按「品种 -> 瓶」的固定顺序加行锁，避免与入库死锁
    - 出库前重量与瓶记录偏差超过容差时只返回提示，不拦截
    """
    operator_name = operator.real_name or operator.username
    weight_warning = None

    try:
        # 1. 先查瓶，拿到 chemical_id（chemical_id 不会变，读一次即可）
        bottle = bottle_crud.get_bottle_by_no(db, body.bottle_no)
        if bottle is None:
            raise _not_found("试剂瓶不存在")

        # 2. 锁品种，再锁瓶（与入库保持同样顺序）
        chemical = chemical_crud.get_chemical_for_update(db, bottle.chemical_id)
        if chemical is None:
            raise _bad_request("该瓶所属化学品不存在或已删除")

        bottle = bottle_crud.get_bottle_by_no(db, body.bottle_no, for_update=True)
        if bottle is None:
            raise _not_found("试剂瓶不存在")

        if bottle.status == BottleStatus.SCRAPPED:
            raise _bad_request("该瓶已报废，不能出库")
        if bottle.status != BottleStatus.IN_STOCK:
            raise _bad_request("该瓶已用完，不能出库")

        if body.weight_after >= body.weight_before:
            raise _bad_request("出库后毛重必须小于出库前毛重")
        if body.weight_after < bottle.tare_weight:
            raise _bad_request("出库后毛重不能小于皮重")

        quantity = body.weight_before - body.weight_after
        if quantity <= 0:
            raise _bad_request("出库量必须大于 0")
        if quantity > chemical.stock:
            raise _bad_request("出库量大于品种总库存，请先对账")

        # 3. 与瓶记录比较，超过容差只提示
        expected = bottle.current_weight
        tolerance = max(WEIGHT_TOLERANCE_G, expected * WEIGHT_TOLERANCE_RATIO)
        diff = abs(body.weight_before - expected)
        if diff > tolerance:
            weight_warning = (
                f"出库前重量与瓶记录相差 {float(diff):.2f} g，"
                "可能有未登记损耗或拿错瓶，请确认"
            )

        # 4. 写流水、更新瓶、扣减品种总库存
        before_stock = chemical.stock
        after_stock = before_stock - quantity
        record = record_crud.create_record(
            db,
            {
                "chemical_id": chemical.id,
                "bottle_id": bottle.id,
                "operator_id": operator.id,
                "type": StockRecordType.OUT,
                "quantity": quantity,
                "weight_before": body.weight_before,
                "weight_after": body.weight_after,
                "before_stock": before_stock,
                "after_stock": after_stock,
                "purpose": body.purpose,
            },
        )

        bottle.current_weight = body.weight_after
        # 净量低于阈值视为用完；条码保留，后续可重新入库复用
        if (body.weight_after - bottle.tare_weight) <= EMPTY_NET_THRESHOLD:
            bottle.status = BottleStatus.EMPTY
        chemical.stock = after_stock

        db.commit()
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
        chemical_stock=float(chemical.stock),
        weight_warning=weight_warning,
    )


# ==================== 记录查询与导出 ====================

EXPORT_HEADERS = [
    "序号",
    "类型",
    "瓶码",
    "化学品名称",
    "CAS号",
    "规格",
    "纯度",
    "入库量(g)",
    "出库前重量(g)",
    "出库后重量(g)",
    "出库量(g)",
    "操作前库存(g)",
    "操作后库存(g)",
    "操作人员",
    "用途",
    "操作时间",
]

EXPORT_COLUMN_WIDTHS = [6, 8, 18, 16, 14, 10, 8, 12, 14, 14, 12, 14, 14, 12, 20, 20]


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
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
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
        start_date=start_date,
        end_date=end_date,
        keyword=keyword.strip() if keyword else None,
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
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
) -> tuple[bytes, str]:
    """按筛选条件导出全部记录为 xlsx，返回 (文件内容, 文件名)"""
    _validate_date_range(start_date, end_date)
    keyword = keyword.strip() if keyword else None

    records = record_crud.list_all_records(
        db,
        record_type=record_type,
        chemical_id=chemical_id,
        operator_id=operator_id,
        start_date=start_date,
        end_date=end_date,
        keyword=keyword,
    )

    now = datetime.now()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "出入库记录"
    sheet.sheet_view.showGridLines = False

    # 标题行
    sheet.merge_cells("A1:P1")
    title_cell = sheet["A1"]
    title_cell.value = "化学品出入库记录"
    title_cell.font = Font(size=14, bold=True)
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[1].height = 28

    # 筛选说明行
    filter_parts = [
        f"导出时间：{now:%Y-%m-%d %H:%M:%S}",
        f"记录数：{len(records)}",
    ]
    if record_type is not None:
        filter_parts.append("类型：" + ("入库" if record_type == StockRecordType.IN else "出库"))
    if chemical_id is not None:
        filter_parts.append(f"化学品ID：{chemical_id}")
    if start_date is not None:
        filter_parts.append(f"开始日期：{start_date}")
    if end_date is not None:
        filter_parts.append(f"结束日期：{end_date}")
    if keyword:
        filter_parts.append(f"关键字：{keyword}")
    sheet.merge_cells("A2:P2")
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
            float(record.before_stock),
            float(record.after_stock),
            record.operator.real_name or record.operator.username,
            record.purpose or "",
            record.created_at.strftime("%Y-%m-%d %H:%M:%S") if record.created_at else "",
        ]
        for col, value in enumerate(values, 1):
            cell = sheet.cell(row=row, column=col, value=value)
            cell.border = border
            if col in (1, 2, 16):
                cell.alignment = center
            elif col in (8, 9, 10, 11, 12, 13):
                cell.alignment = right
                cell.number_format = "0.00"

    for col, width in enumerate(EXPORT_COLUMN_WIDTHS, 1):
        sheet.column_dimensions[get_column_letter(col)].width = width

    sheet.freeze_panes = "A4"
    sheet.auto_filter.ref = f"A3:P{3 + len(records)}" if records else "A3:P3"

    buffer = BytesIO()
    workbook.save(buffer)
    filename = f"出入库记录_{now:%Y%m%d_%H%M%S}.xlsx"
    return buffer.getvalue(), filename
