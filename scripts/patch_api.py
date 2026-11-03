path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/lib/api.ts"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

target1 = """  AssessmentResponse,
  AssessmentSubmitResponse,"""

replacement1 = """  AssessmentResponse,
  AssessmentSubmitResponse,
  AssessmentAnswerItem,"""

target2 = """  async submitAssessment(id: number, answers: Record<string, number>): Promise<AssessmentSubmitResponse> {"""

replacement2 = """  async submitAssessment(id: number, answers: AssessmentAnswerItem[] | Record<string, number>): Promise<AssessmentSubmitResponse> {"""

if target1 in text and target2 in text:
    text = text.replace(target1, replacement1, 1).replace(target2, replacement2, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("api.ts patched successfully")
else:
    print("Targets not found in api.ts")
