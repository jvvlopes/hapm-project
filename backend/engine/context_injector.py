import os
from database.models import SessionLocal, Sprint
from utils.logger import get_logger

logger = get_logger("ContextInjector")

def get_strategic_context() -> str:
    base_context = ""
    context_path = os.path.join(os.path.dirname(__file__), "..", "data", "strategic_context.txt")
    if os.path.exists(context_path):
        with open(context_path, "r", encoding="utf-8") as f:
            base_context = f.read().strip()

    db = SessionLocal()
    try:
        # Acumula aprendizados de TODAS as sprints fechadas — memória de longo prazo
        closed_sprints = (
            db.query(Sprint)
            .filter(Sprint.status == "closed", Sprint.ai_learnings != None, Sprint.ai_learnings != "")
            .order_by(Sprint.id.asc())
            .all()
        )
        if closed_sprints:
            learnings = "\n".join(f"[{s.name}]: {s.ai_learnings}" for s in closed_sprints)
            base_context += (
                f"\n\n[APRENDIZADOS ACUMULADOS DE SPRINTS ANTERIORES — USE PARA CALIBRAR OS SCORES]:\n"
                f"{learnings}"
            )
            logger.info(f"Lições de {len(closed_sprints)} sprint(s) injetadas no contexto da IA.")
    finally:
        db.close()

    return base_context