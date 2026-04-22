import os
from database.models import SessionLocal, Sprint
from utils.logger import get_logger

logger = get_logger("ContextInjector")

def get_strategic_context() -> str:
    # 1. Lê a estratégia estática da diretoria
    base_context = ""
    context_path = os.path.join(os.path.dirname(__file__), "..", "data", "strategic_context.txt")
    if os.path.exists(context_path):
        with open(context_path, "r", encoding="utf-8") as f:
            base_context = f.read().strip()
            
    # 2. Puxa as lições da última Sprint do Banco de Dados para evoluir a IA
    db = SessionLocal()
    try:
        last_closed_sprint = db.query(Sprint).filter(Sprint.status == "closed").order_by(Sprint.id.desc()).first()
        if last_closed_sprint and last_closed_sprint.ai_learnings:
            evolution_context = f"\n\n[APRENDIZADOS DE SPRINTS ANTERIORES PARA CALIBRAR CÁLCULOS]:\n{last_closed_sprint.ai_learnings}"
            base_context += evolution_context
            logger.info("Lições de Sprints anteriores injetadas no contexto da IA.")
    finally:
        db.close()
        
    return base_context