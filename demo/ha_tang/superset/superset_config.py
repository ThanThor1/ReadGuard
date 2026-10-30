# Cau hinh Superset cho demo ContractGate (mot nguoi dung, khong phan quyen).
SECRET_KEY = "contractgate-demo-secret-key-khong-dung-cho-production"
SQLALCHEMY_DATABASE_URI = "sqlite:////app/superset_home/superset.db"
# Tat CSRF de script dung REST API tao dashboard; demo noi bo, khong co dang nhap that.
WTF_CSRF_ENABLED = False
TALISMAN_ENABLED = False
FEATURE_FLAGS = {"DASHBOARD_RBAC": False}
# Dashboard tu lam moi; bang bao_cao.* doi moi khi ContractGate xuat.
CACHE_CONFIG = {"CACHE_TYPE": "NullCache"}
DATA_CACHE_CONFIG = {"CACHE_TYPE": "NullCache"}
BABEL_DEFAULT_LOCALE = "en"
