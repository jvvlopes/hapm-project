from fastapi import FastAPI, UploadFile, File, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
import asyncio 

from database.models import init_db, SessionLocal, Sprint, Feature
from utils.data_parser import excel_to_canonical_json
from engine.quantitative import process_quantitative
from engine.semantic import evaluate_semantics
from engine.fusion import fuse_scores
from engine.retrospective import analyze_sprint_retro
from utils.logger import get_logger

init_db() # Inicializa o banco ao rodar a API
logger = get_logger("API_Main")
app = FastAPI(title="HAPM API - Continuous Learning")

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

# Rota Antiga: Prioriza o Arquivo
@app.post("/upload-and-prioritize")
async def upload_file(file: UploadFile = File(...)):
    backlog_items = excel_to_canonical_json(file.file)
    system_data = {"weight_configuration": {"quantitative_weight": 0.4, "semantic_weight": 0.4, "strategic_weight": 0.2}, "backlog": backlog_items}
    for item in system_data["backlog"]:
        ai_data = await evaluate_semantics(item)
        item.update({
            "innovation_score": ai_data.get("innovation_score", 5),
            "risk_adjustment_score": ai_data.get("risk_adjustment_score", 5),
            "semantic_value_score": ai_data.get("semantic_value_score", 5),
            "ai_justification": ai_data.get("ai_justification", "")
        })
        await asyncio.sleep(2)
    system_data["backlog"] = process_quantitative(system_data["backlog"])
    return fuse_scores(system_data)

# NOVA ROTA: Salvar Resultado como uma Sprint Ativa
@app.post("/sprints/create")
async def create_sprint(data: dict, db: Session = Depends(get_db)):
    new_sprint = Sprint(name="Sprint " + str(db.query(Sprint).count() + 1), status="active")
    db.add(new_sprint)
    db.commit()
    db.refresh(new_sprint)
    
    for item in data.get("backlog", []):
        feat = Feature(
            sprint_id=new_sprint.id,
            title=item.get("title"),
            description=item.get("description", ""),
            estimated_effort=item.get("effort_story_points", 0)
        )
        db.add(feat)
    db.commit()
    return {"message": "Sprint criada", "sprint_id": new_sprint.id}

# NOVA ROTA: Fechar Sprint e Gerar Insights Ágeis
@app.post("/sprints/{sprint_id}/retrospective")
async def close_sprint_retro(sprint_id: int, feedback_data: list, db: Session = Depends(get_db)):
    sprint = db.query(Sprint).filter(Sprint.id == sprint_id).first()
    if not sprint: raise HTTPException(status_code=404)
    
    sprint_features = []
    for fb in feedback_data:
        feature = db.query(Feature).filter(Feature.id == fb["feature_id"]).first()
        if feature:
            feature.actual_effort = fb["actual_effort"]
            feature.team_feedback = fb["team_feedback"]
            sprint_features.append({"title": feature.title, "estimated": feature.estimated_effort, "actual": feature.actual_effort, "feedback": feature.team_feedback})
    
    db.commit()
    
    # Chama a IA para agir como Scrum Master
    retro_analysis = await analyze_sprint_retro(sprint_features)
    
    # Salva as lições no banco para a PRÓXIMA sprint ler no context_injector
    sprint.status = "closed"
    sprint.ai_learnings = retro_analysis.get("ai_learnings_for_next_sprint", "")
    db.commit()
    
    return retro_analysis