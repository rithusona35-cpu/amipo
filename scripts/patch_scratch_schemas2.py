path = r"C:/Users/AnbuRithu/.gemini/antigravity-ide/scratch/ncct-auth/backend/app/schemas.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

target = """class AssessmentSubmitRequest(BaseModel):
    answers: Dict[str, int] = Field(..., description="Dict of question_id -> selected_option_index")

class SkillScoreItem(BaseModel):
    skill_id: int
    skill_name: str
    marks_obtained: int
    total_marks: int
    percentage: float

class AssessmentSubmitResponse(BaseModel):
    result_id: int
    assessment_id: int
    trainee_id: Optional[str] = None
    overall_score: float
    total_marks_earned: int
    total_marks_possible: int
    skill_wise_score: Dict[str, SkillScoreItem]
    is_current: bool = True
    submitted_at: datetime"""

replacement = """class AssessmentAnswerItem(BaseModel):
    question_id: int
    selected_option: Union[int, str]

class AssessmentSubmitRequest(BaseModel):
    answers: Union[List[AssessmentAnswerItem], Dict[str, Union[int, str]]]

class SkillScoreItem(BaseModel):
    skill_id: int
    skill_name: str
    marks_obtained: int
    total_marks: int
    percentage: float
    score: Optional[float] = None
    model_config = ConfigDict(from_attributes=True)

class AssessmentSubmitResponse(BaseModel):
    result_id: int
    assessment_id: int
    trainee_id: Optional[str] = None
    overall_score: float
    total_marks_earned: int
    total_marks_possible: int
    skill_wise_score: Dict[str, Any]
    is_current: bool = True
    submitted_at: datetime"""

if target in text:
    text = text.replace(target, replacement, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("scratch schemas.py patched successfully")
else:
    print("Target not found")
