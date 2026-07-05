import os

MONGODB_URL = os.environ.get("MONGODB_URL", "mongodb://localhost:27017/archguard_tracking")
DB_NAME = os.environ.get("DB_NAME", "archguard_tracking")

# Service Configuration
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8000"))
DEBUG = os.environ.get("DEBUG", "False").lower() in ("true", "1", "t")

# Version metadata info
PARSER_VERSION = "1.0.0"
GRAPH_VERSION = "1.0.0"
REPORT_VERSION = "1.0.0"
