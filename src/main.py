from fastapi import FastAPI, HTTPException
from src.analyser import analyse_job
from src.ai_analyser import analyse_job_with_ai
from src.models import JobDescription, JobAnalysis, AIJobAnalysis
from src.exceptions import AIServiceError, AgentExecutionError
from src.job_matcher import match_job
from src.models import JobMatchResult


app = FastAPI()


@app.get("/")
def read_root():
    return {"message": "Welcome to the AI Job Analyzer App to be!"}


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/analyse-job", response_model=JobAnalysis)
def analyse_job_endpoint(job: JobDescription):
    analysis_result = analyse_job(job.description)
    return analysis_result


@app.post("/ai/analyse-job", response_model=AIJobAnalysis)
def ai_analyse_job_endpoint(job: JobDescription):
    try:
        analysis_result = analyse_job_with_ai(job.description)
        return analysis_result
    except AIServiceError:
        raise HTTPException(status_code=503, detail="AI service is temporarily unavailable")


@app.post("/ai/match-job", response_model=JobMatchResult)
def match_job_endpoint(job: JobDescription):
    try:
        return match_job(job.description)
    except AgentExecutionError as exc:
        raise HTTPException(
            status_code=503, 
            detail="Job matching is temporarily unavailable.",
        ) from exc
        