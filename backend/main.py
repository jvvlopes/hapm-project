from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
import json
import scipy.stats as stats

from utils.data_parser import excel_to_canonical_json
from engine.quantitative import process_quantitative
from engine.semantic import evaluate_semantics
from engine.fusion import fuse_scores
from utils.logger import get_logger

logger = get_logger("API_Main")
app = FastAPI(title="HAPM API - TCC")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/upload-and-prioritize")
async def upload_file(file: UploadFile = File(...)):
    logger.info(f"Recebido arquivo: {file.filename}")
    backlog_items = excel_to_canonical_json(file.file)
    
    system_data = {
        "weight_configuration": {
            "quantitative_weight": 0.4,
            "semantic_weight": 0.4,
            "strategic_weight": 0.2
        },
        "backlog": backlog_items
    }

    # 1º PASSO: IA avalia o texto E INFERE dados faltantes (Data Imputation)
    for item in system_data["backlog"]:
        ai_data = evaluate_semantics(item)
        
        # Aplica os scores semânticos
        item["innovation_score"] = ai_data.get("innovation_score", 5)
        item["risk_adjustment_score"] = ai_data.get("risk_adjustment_score", 5)
        item["semantic_value_score"] = ai_data.get("semantic_value_score", 5)
        item["ai_justification"] = ai_data.get("ai_justification", "")
        
        # Injeta os dados quantitativos que a IA "adivinhou" para suprir o que o PM esqueceu
        item["ai_imputed_fields"] = []
        if "imputed_metrics" in ai_data:
            for key, predicted_value in ai_data["imputed_metrics"].items():
                item[key] = predicted_value
                item["ai_imputed_fields"].append(key)

    # 2º PASSO: Agora que a planilha está "completa", rodamos a Matemática Exata
    system_data["backlog"] = process_quantitative(system_data["backlog"])

    # 3º PASSO: Fusão (O Score Híbrido Final)
    final_data = fuse_scores(system_data)
    
    logger.info("Priorização finalizada com sucesso.")
    return final_data