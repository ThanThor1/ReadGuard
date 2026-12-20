# Cấu hình Superset cho demo M7 (một người dùng, không phân quyền thật; cổng chỉ mở trên 127.0.0.1).
SECRET_KEY = "cg-m7-demo-secret-key-khong-dung-cho-production"
SQLALCHEMY_DATABASE_URI = "sqlite:////app/superset_home/superset.db"
# Tắt CSRF để script dùng REST API tạo dashboard; demo nội bộ.
WTF_CSRF_ENABLED = False
TALISMAN_ENABLED = False
# Dashboard RBAC: gán vai trò Public cho dashboard "ReadGuard" để xem không cần đăng nhập (chụp ảnh bằng
# Chrome headless); vai trò Public chỉ được xem dashboard đó và dataset của các biểu đồ trên nó.
FEATURE_FLAGS = {"DASHBOARD_RBAC": True}
AUTH_ROLE_PUBLIC = "Public"
PUBLIC_ROLE_LIKE = "Gamma"
# Số liệu đổi sau mỗi lô: tắt cache.
CACHE_CONFIG = {"CACHE_TYPE": "NullCache"}
DATA_CACHE_CONFIG = {"CACHE_TYPE": "NullCache"}
BABEL_DEFAULT_LOCALE = "en"
# Biểu đồ Handlebars của dashboard (demo/pipeline/dashboard.py) cần thẻ <style> (ô "CSS" của biểu đồ) và thuộc tính
# class để tô ô chỉ số, dải trạng thái, nhãn tình trạng. Bộ lọc HTML mặc định (schema GitHub) gỡ cả hai; ở đây chỉ mở
# thêm đúng hai thứ đó, vẫn giữ bộ lọc (không cho script, không cho thuộc tính style).
HTML_SANITIZATION_SCHEMA_EXTENSIONS = {
    "tagNames": ["style"],
    "attributes": {"*": ["className", "title"]},
}
# Số trên biểu đồ theo cách viết Việt Nam (khớp các ô chữ): phân cách nghìn bằng dấu chấm, thập phân bằng dấu phẩy.
D3_FORMAT = {"decimal": ",", "thousands": ".", "grouping": [3], "currency": ["", " đ"]}
