"""앱 오류 → JSON {code, message} 응답."""


class AppError(Exception):
    status = 400
    code = "ERROR"

    def __init__(self, message: str, **extra):
        super().__init__(message)
        self.message = message
        self.extra = extra


class ValidationError(AppError):
    status, code = 400, "VALIDATION"


class NotFound(AppError):
    status, code = 404, "NOT_FOUND"


class NotLoggedIn(AppError):
    status, code = 401, "NOT_LOGGED_IN"


class PermissionDenied(AppError):
    """erpmgr 가 권한 정책으로 막음(ERP 호출 전)."""
    status, code = 403, "PERMISSION_DENIED"


class ConfirmRequired(AppError):
    """쓰기 호출 전 사용자 확인 필요."""
    status, code = 409, "CONFIRM_REQUIRED"


class ErpError(AppError):
    """ERP 서버 연결 실패."""
    status, code = 502, "ERP_UNREACHABLE"
