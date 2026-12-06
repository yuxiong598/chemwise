"""
在这里导入所有模型，保证 Base.metadata.create_all 能发现它们
"""
from app.models.user import User, UserRole, UserStatus  # noqa: F401
from app.models.chemical_category import ChemicalCategory  # noqa: F401
from app.models.chemical import Chemical  # noqa: F401
from app.models.chemical_bottle import BottleStatus, ChemicalBottle  # noqa: F401
from app.models.stock_record import StockRecord, StockRecordType  # noqa: F401
from app.models.ocr_record import OcrRecord, TerminalOcrScope  # noqa: F401
from app.models.user_face import UserFace  # noqa: F401
from app.models.chemical_loan import ChemicalLoan  # noqa: F401
from app.models.hazard_category import HazardCategory  # noqa: F401
from app.models.laboratory import Laboratory, LaboratoryAccount, LaboratoryMember, LaboratoryRole, TerminalSession  # noqa: F401
from app.models.laboratory_stock import LaboratoryStock  # noqa: F401
from app.models.stock_operation_verification import StockOperationVerification  # noqa: F401
