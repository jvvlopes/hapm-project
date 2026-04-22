from sqlalchemy import Column, Integer, String, Float, Text, ForeignKey, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker, relationship

Base = declarative_base()

class Sprint(Base):
    __tablename__ = "sprints"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, default="Nova Sprint")
    status = Column(String, default="planning") # planning, active, closed
    ai_learnings = Column(Text, nullable=True) # Lições que a IA extraiu no fim da sprint
    features = relationship("Feature", back_populates="sprint")

class Feature(Base):
    __tablename__ = "features"
    id = Column(Integer, primary_key=True, index=True)
    sprint_id = Column(Integer, ForeignKey("sprints.id"))
    title = Column(String)
    description = Column(Text)
    estimated_effort = Column(Float) # O que foi planejado
    actual_effort = Column(Float, nullable=True) # O que realmente aconteceu
    team_feedback = Column(Text, nullable=True) # Comentário da retrospectiva
    sprint = relationship("Sprint", back_populates="features")

# Configuração do SQLite Local
engine = create_engine("sqlite:///./hapm_agile.db", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    Base.metadata.create_all(bind=engine)