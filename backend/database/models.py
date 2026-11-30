from sqlalchemy import Column, Integer, String, Float, Text, ForeignKey, create_engine, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from datetime import datetime

Base = declarative_base()

class Sprint(Base):
    __tablename__ = "sprints"
    id           = Column(Integer, primary_key=True, index=True)
    name         = Column(String, default="Nova Sprint")
    status       = Column(String, default="planning")   # planning | active | closed | cancelled
    ai_learnings = Column(Text, nullable=True)
    created_at   = Column(DateTime, default=datetime.utcnow)
    started_at   = Column(DateTime, nullable=True)
    estimated_at = Column(DateTime, nullable=True)   # quando a sessão de estimativa foi concluída (ou pulada)
    ended_at     = Column(DateTime, nullable=True)
    features     = relationship("Feature", back_populates="sprint")

class Prioritization(Base):
    __tablename__ = "prioritizations"
    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String, default="Nova Priorização")
    filename    = Column(String, nullable=True)
    result_json = Column(Text)                           # resultado completo da fusão (backlog + scores + breakdowns)
    status      = Column(String, default="draft")        # draft | promoted
    origin      = Column(String, default="upload")       # upload | leftover (restante de promoção parcial)
    sprint_id   = Column(Integer, ForeignKey("sprints.id"), nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow)

class Feature(Base):
    __tablename__ = "features"
    id                    = Column(Integer, primary_key=True, index=True)
    sprint_id             = Column(Integer, ForeignKey("sprints.id"))
    title                 = Column(String)
    description           = Column(Text)
    estimated_effort      = Column(Float)
    actual_effort         = Column(Float, nullable=True)
    estimated_hours_team  = Column(Float, nullable=True)   # mediana da votação (Planning Poker)
    suggested_hours_ai    = Column(Float, nullable=True)   # sugestão do Ollama via histórias similares do histórico
    actual_hours          = Column(Float, nullable=True)
    team_feedback         = Column(Text, nullable=True)
    final_priority_score  = Column(Float, nullable=True)
    priority_rank         = Column(Integer, nullable=True)
    priority_category     = Column(String, nullable=True)
    created_at            = Column(DateTime, default=datetime.utcnow)
    sprint                = relationship("Sprint", back_populates="features")

engine       = create_engine("sqlite:///./hapm_agile.db", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    Base.metadata.create_all(bind=engine)