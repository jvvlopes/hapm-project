import os
from utils.logger import get_logger

logger = get_logger("ContextInjector")

def get_strategic_context() -> str:
    """
    Lê as diretrizes de negócio estáticas para injeção de contexto no LLM.
    Isso substitui a complexidade de um RAG vetorial por uma injeção direta e eficiente.
    """
    context_path = os.path.join(os.path.dirname(__file__), "..", "data", "strategic_context.txt")
    try:
        if os.path.exists(context_path):
            with open(context_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                logger.info("Contexto estratégico carregado com sucesso para injeção.")
                return content
        else:
            logger.warning("Arquivo strategic_context.txt não encontrado.")
            return "Priorize o valor para o cliente e a estabilidade do sistema."
    except Exception as e:
        logger.error(f"Erro ao ler contexto estratégico: {e}")
        return ""