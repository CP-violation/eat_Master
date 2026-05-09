from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.config import Settings

settings = Settings()
# 1) 创建全局 Engine
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    echo=settings.debug,
)

# 2) 创建 Session 工厂
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)

# 3) 推荐写一个获取 Session 的辅助函数
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# 4) 可选：写一个简单的连通性测试函数
def test_connection():
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 1"))
        print("DB connection OK:", result.scalar())