# Cấu hình Superset cho demo ContractGate (một người dùng, không phân quyền).
SECRET_KEY = "contractgate-demo-secret-key-khong-dung-cho-production"
SQLALCHEMY_DATABASE_URI = "sqlite:////app/superset_home/superset.db"
# Tắt CSRF để script dùng REST API tạo dashboard; demo nội bộ, không có đăng nhập thật.
WTF_CSRF_ENABLED = False
TALISMAN_ENABLED = False
FEATURE_FLAGS = {"DASHBOARD_RBAC": False}
# Dashboard tự làm mới; bảng bao_cao.* đổi mỗi khi ContractGate xuất.
CACHE_CONFIG = {"CACHE_TYPE": "NullCache"}
DATA_CACHE_CONFIG = {"CACHE_TYPE": "NullCache"}
BABEL_DEFAULT_LOCALE = "en"
