import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .tenancy import install_rls_session_context

install_rls_session_context()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://testos:testos@localhost:5432/testos",
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
